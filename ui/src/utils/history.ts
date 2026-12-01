/**
 * Recently opened items and recent searches, shown by the search boxes while
 * they are empty (the library search and the command palette). Both live in
 * localStorage only and are validated on read:
 *   - `lm-ui.recent`: per library, the last 20 items whose details were opened;
 *   - `lm-ui.search.history`: the last 10 committed queries (all libraries).
 * `historyRevision` changes on every write so open search boxes re-read.
 */
import { ref } from 'vue'
import { readJson, writeStorage } from './storage'
import type { SuggestItem, SuggestOption } from './suggest'

export const RECENT_KEY = 'lm-ui.recent'
export const SEARCH_HISTORY_KEY = 'lm-ui.search.history'
export const RECENT_LIMIT = 20
export const SEARCH_HISTORY_LIMIT = 10

/** What a recent entry keeps of a search hit: enough to show it and to reopen it by key. */
export type RecentItem = Omit<SuggestItem, 'payload'> & { at: number }
export type RecentStore = Record<string, RecentItem[]>

export const historyRevision = ref(0)

const optionalString = (value: unknown) => value === undefined || typeof value === 'string'

function isRecentItem(value: unknown): value is RecentItem {
  const entry = value as RecentItem | null
  return (
    !!entry &&
    typeof entry.key === 'string' &&
    typeof entry.name === 'string' &&
    typeof entry.at === 'number' &&
    optionalString(entry.secondary) &&
    optionalString(entry.badge) &&
    optionalString(entry.thumb) &&
    (entry.nsfwLevel === undefined || typeof entry.nsfwLevel === 'number')
  )
}

export function readRecent(): RecentStore {
  const raw = readJson<unknown>(RECENT_KEY, {})
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return {}
  return Object.fromEntries(
    Object.entries(raw as Record<string, unknown>).map(([scope, list]) => [scope, Array.isArray(list) ? list.filter(isRecentItem).slice(0, RECENT_LIMIT) : []]),
  )
}

export function readSearches(): string[] {
  const raw = readJson<unknown>(SEARCH_HISTORY_KEY, [])
  return Array.isArray(raw) ? raw.filter((query): query is string => typeof query === 'string' && !!query.trim()).slice(0, SEARCH_HISTORY_LIMIT) : []
}

function save(key: string, value: unknown): void {
  writeStorage(key, JSON.stringify(value))
  historyRevision.value += 1
}

/** Puts an opened item first in its library's list (once), keeping the last 20. */
export function rememberItem(scope: string, item: SuggestItem, at = Date.now()): void {
  const entry: RecentItem = { key: item.key, name: item.name, secondary: item.secondary, badge: item.badge, thumb: item.thumb, nsfwLevel: item.nsfwLevel, at }
  const store = readRecent()
  const list = (store[scope] ?? []).filter((recent) => recent.key !== item.key)
  save(RECENT_KEY, { ...store, [scope]: [entry, ...list].slice(0, RECENT_LIMIT) })
}

/** Puts a query first (case-insensitive duplicates dropped), keeping the last 10. */
export function rememberSearch(query: string): void {
  const text = query.trim()
  if (!text) return
  const rest = readSearches().filter((entry) => entry.toLowerCase() !== text.toLowerCase())
  save(SEARCH_HISTORY_KEY, [text, ...rest].slice(0, SEARCH_HISTORY_LIMIT))
}

/** Forgets the searches and the recent items of the given libraries (every library when omitted). */
export function clearHistory(scopes?: string[]): void {
  const store = readRecent()
  const kept = scopes ? Object.fromEntries(Object.entries(store).filter(([scope]) => !scopes.includes(scope))) : {}
  save(RECENT_KEY, kept)
  save(SEARCH_HISTORY_KEY, [])
}

/** Recent items of the given libraries, newest first, with the library each belongs to. */
export function recentEntries(store: RecentStore, scopes: string[], max: number): { scope: string; item: RecentItem }[] {
  return scopes
    .flatMap((scope) => (store[scope] ?? []).map((item) => ({ scope, item })))
    .sort((a, b) => b.item.at - a.item.at)
    .slice(0, max)
}

/** Options of an empty search box: recent items, recent searches, then "Clear history" (only when there is any). */
export function buildHistoryOptions(recent: { scope: string; item: RecentItem }[], searches: string[], idPrefix: string): SuggestOption[] {
  let n = 0
  const id = () => `${idPrefix}-hist-${n++}`
  const out: SuggestOption[] = [
    ...recent.map(({ scope, item }): SuggestOption => ({ kind: 'recent', id: id(), group: 'recent', scope, item })),
    ...searches.map((query): SuggestOption => ({ kind: 'history', id: id(), group: 'history', query })),
  ]
  if (out.length) out.push({ kind: 'clear', id: id(), group: 'clear' })
  return out
}
