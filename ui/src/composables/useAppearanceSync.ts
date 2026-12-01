/**
 * Appearance sync across browsers (opt-in, `ui_sync`).
 *
 * localStorage stays the source of first paint. With sync on, the whole UI
 * state (theme, highlight, text size, density, per-library view options,
 * saved views) is kept in the backend setting `ui_state`:
 * - after the settings load (and when the toggle is switched on) a server copy
 *   with a newer `updated_at` than the local one is applied through the
 *   existing validated readers; invalid values are skipped one by one;
 * - a local change is written back as the whole object, debounced.
 * Last writer wins. Recents and search history are not synced.
 */

import { computed, watch } from 'vue'
import { settingsApi } from '@/api/endpoints'
import { useAppSettings } from '@/composables/useAppSettings'
import { TEXT_SCALES, useAppearance, type TextScale } from '@/composables/useAppearance'
import { UI_STATE_APPLIED, UI_STATE_CHANGED, sanitizeLibraryState, sanitizeViews, viewsKey, type SavedView } from '@/composables/useLibraryFilters'
import { useTheme, type Density } from '@/composables/useTheme'
import { isHighlightChoice } from '@/themes/highlight'
import { SYSTEM_THEME } from '@/themes/registry'
import { readStorage, writeStorage } from '@/utils/storage'

export const SYNC_SETTING = 'ui_sync'
export const STATE_SETTING = 'ui_state'
export const UPDATED_AT_KEY = 'lm-ui.sync.updated_at'
export const PUSH_DELAY_MS = 2000

const LIBRARY_PREFIX = 'lm-ui.library.'
const VIEWS_PREFIX = 'lm-ui.views.'
const KEY_RE = /^[\w-]{1,32}$/
// User theme ids are only known once the theme list loaded, so any plausible id passes; resolveThemeId falls back for an unknown one.
const THEME_ID_RE = /^[\w.-]{1,64}$/

interface Appearance {
  theme: string
  highlight: string
  scale: TextScale
  density: Density
}

interface UiState {
  v: 1
  updated_at: number
  appearance: Partial<Appearance>
  libraries: Record<string, Record<string, unknown>>
  views: Record<string, SavedView[]>
}

type UiStateBody = Omit<UiState, 'updated_at'>

const { settings, load, patch } = useAppSettings()
const enabled = computed(() => settings.value?.[SYNC_SETTING] === true)
let started = false
let timer: ReturnType<typeof setTimeout> | undefined
/** JSON of the last state that matched the server (applied or pushed): an event that changes nothing is not a change. */
let synced: string | null = null

const isObject = (value: unknown): value is Record<string, unknown> => !!value && typeof value === 'object' && !Array.isArray(value)

function localUpdatedAt(): number {
  const value = Number(readStorage(UPDATED_AT_KEY))
  return Number.isFinite(value) ? value : 0
}

function storageKeys(prefix: string): string[] {
  try {
    return Object.keys(window.localStorage).filter((key) => key.startsWith(prefix) && KEY_RE.test(key.slice(prefix.length)))
  } catch {
    return []
  }
}

function readParsed(key: string): unknown {
  try {
    return JSON.parse(readStorage(key) || 'null')
  } catch {
    return null
  }
}

function collect(): UiStateBody {
  const { choice, density } = useTheme()
  const { highlight, scale } = useAppearance()
  const libraries: UiState['libraries'] = {}
  for (const key of storageKeys(LIBRARY_PREFIX)) {
    const library = sanitizeLibraryState(readParsed(key))
    if (Object.keys(library).length) libraries[key.slice(LIBRARY_PREFIX.length)] = library
  }
  const views: UiState['views'] = {}
  for (const key of storageKeys(VIEWS_PREFIX)) {
    const list = sanitizeViews(readParsed(key))
    if (list.length) views[key.slice(VIEWS_PREFIX.length)] = list
  }
  return { v: 1, appearance: { theme: choice.value, highlight: highlight.value, scale: scale.value, density: density.value }, libraries, views }
}

/** The server copy when it has the expected shape; its values are validated field by field when applied. */
function readServerState(): UiState | null {
  const raw = settings.value?.[STATE_SETTING]
  if (!isObject(raw) || raw.v !== 1 || typeof raw.updated_at !== 'number' || !Number.isFinite(raw.updated_at)) return null
  return {
    v: 1,
    updated_at: raw.updated_at,
    appearance: isObject(raw.appearance) ? raw.appearance : {},
    libraries: isObject(raw.libraries) ? (raw.libraries as UiState['libraries']) : {},
    views: isObject(raw.views) ? (raw.views as UiState['views']) : {},
  }
}

function applyState(state: UiState): void {
  const { setTheme, setDensity } = useTheme()
  const { setHighlight, setScale } = useAppearance()
  const a = state.appearance
  if (typeof a.theme === 'string' && (a.theme === SYSTEM_THEME || THEME_ID_RE.test(a.theme))) setTheme(a.theme)
  if (a.density === 'comfortable' || a.density === 'compact') setDensity(a.density)
  if (TEXT_SCALES.includes(a.scale as TextScale)) setScale(a.scale as TextScale)
  if (typeof a.highlight === 'string' && isHighlightChoice(a.highlight)) setHighlight(a.highlight)
  for (const [prefix, value] of Object.entries(state.libraries)) {
    if (!KEY_RE.test(prefix)) continue
    const library = sanitizeLibraryState(value)
    if (Object.keys(library).length) writeStorage(LIBRARY_PREFIX + prefix, JSON.stringify(library))
  }
  for (const [prefix, value] of Object.entries(state.views)) {
    if (!KEY_RE.test(prefix)) continue
    writeStorage(viewsKey(prefix), JSON.stringify(sanitizeViews(value)))
  }
  // Mounted library pages re-read their storage.
  window.dispatchEvent(new Event(UI_STATE_APPLIED))
}

async function push(): Promise<void> {
  timer = undefined
  if (!enabled.value) return
  const body = collect()
  const updatedAt = localUpdatedAt() || Date.now()
  writeStorage(UPDATED_AT_KEY, String(updatedAt))
  const state: UiState = { ...body, updated_at: updatedAt }
  try {
    await settingsApi.update({ [STATE_SETTING]: state })
    synced = JSON.stringify(body)
    patch({ [STATE_SETTING]: state })
  } catch {
    // Offline or refused: the next change tries again.
  }
}

function schedulePush(): void {
  if (!enabled.value) return
  clearTimeout(timer)
  timer = setTimeout(() => void push(), PUSH_DELAY_MS)
}

/** A local change: stamp it and, with sync on, send it after a quiet period. */
function onLocalChange(): void {
  if (JSON.stringify(collect()) === synced) return
  writeStorage(UPDATED_AT_KEY, String(Date.now()))
  schedulePush()
}

/** A newer server copy wins; otherwise a newer (or `forcePush`ed) local copy is sent. */
function reconcile(forcePush = false): void {
  if (!enabled.value) return
  const server = readServerState()
  const local = localUpdatedAt()
  if (server && server.updated_at > local) {
    applyState(server)
    writeStorage(UPDATED_AT_KEY, String(server.updated_at))
    synced = JSON.stringify(collect())
  } else if (forcePush || local > (server?.updated_at ?? 0)) {
    schedulePush()
  }
}

function start(): void {
  if (started) return
  started = true
  const { choice, density } = useTheme()
  const { highlight, scale } = useAppearance()
  watch([choice, density, highlight, scale], onLocalChange)
  window.addEventListener(UI_STATE_CHANGED, onLocalChange)
  watch(enabled, (on) => on && reconcile())
  void load().then(() => reconcile())
}

export function useAppearanceSync() {
  return {
    enabled,
    start,
    /** The toggle: saves `ui_sync`; switching on adopts a newer server copy or sends this browser's. */
    async setEnabled(on: boolean): Promise<void> {
      await settingsApi.update({ [SYNC_SETTING]: on })
      patch({ [SYNC_SETTING]: on })
      if (on) reconcile(true)
      else clearTimeout(timer)
    },
  }
}
