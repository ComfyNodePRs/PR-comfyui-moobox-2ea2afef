<script setup lang="ts">
/**
 * Server folder picker (useDirectoryPicker), mounted by App.vue while a request is open. Opens on the given path (empty =
 * the server's home folder), lists sub-folders, goes up (a Windows drive root
 * goes up to the drive list), takes a typed path, creates a sub-folder and
 * resolves with the chosen folder. A failed listing (no access, gone) keeps
 * the previous one on screen with the error under the path.
 *
 * Keyboard in the list: arrows move, Enter opens, Backspace goes up.
 */
import { computed, nextTick, onMounted, ref } from 'vue'
import AppIcon from './AppIcon.vue'
import ModalShell from './ModalShell.vue'
import { directoriesApi, type DirectoryListing } from '@/api/directories'
import { useDirectoryPicker } from '@/composables/useDirectoryPicker'
import { createErrorText, middleTruncate } from '@/utils/directories'
import { t } from '@/i18n'

const { pickerState } = useDirectoryPicker()

const listing = ref<DirectoryListing | null>(null)
const loading = ref(true)
const error = ref<string | null>(null)
const pathInput = ref(pickerState.value?.initial ?? '')
const active = ref(0)
const newOpen = ref(false)
const newName = ref('')
const newInput = ref<HTMLInputElement | null>(null)
const creating = ref(false)
const createError = ref<string | null>(null)
let request = 0

const current = computed(() => listing.value?.current_path ?? '')
const canGoUp = computed(() => !!listing.value && listing.value.parent_path !== null)
const canSelect = computed(() => !!current.value && !loading.value)
const entries = computed(() => listing.value?.directories ?? [])
const optionId = (index: number) => `dir-picker-option-${index}`

async function load(path: string, fallbackHome = false): Promise<void> {
  const mine = ++request
  loading.value = true
  error.value = null
  try {
    const result = await directoriesApi.browse(path)
    if (mine !== request) return
    listing.value = result
    pathInput.value = result.current_path
    active.value = 0
    newOpen.value = false
  } catch (err) {
    if (mine !== request) return
    // Nothing to show yet (the start path is gone): fall back to the server's default folder.
    if (fallbackHome && !listing.value) return load('')
    error.value = (err as Error).message
  } finally {
    if (mine === request) loading.value = false
  }
}

onMounted(() => void load(pathInput.value, true))

function go(): void {
  const path = pathInput.value.trim()
  if (path) void load(path)
}

function up(): void {
  const parent = listing.value?.parent_path
  if (parent) void load(parent)
}

function open(index: number): void {
  const entry = entries.value[index]
  if (entry) void load(entry.path)
}

function move(delta: number): void {
  if (!entries.value.length) return
  active.value = Math.min(entries.value.length - 1, Math.max(0, active.value + delta))
  void nextTick(() => document.getElementById(optionId(active.value))?.scrollIntoView({ block: 'nearest' }))
}

function onListKey(event: KeyboardEvent): void {
  if (event.key === 'ArrowDown') move(1)
  else if (event.key === 'ArrowUp') move(-1)
  else if (event.key === 'Home') move(-active.value)
  else if (event.key === 'End') move(entries.value.length)
  else if (event.key === 'Enter') open(active.value)
  else if (event.key === 'Backspace') up()
  else return
  event.preventDefault()
}

async function showNew(): Promise<void> {
  newOpen.value = true
  newName.value = ''
  createError.value = null
  await nextTick()
  newInput.value?.focus()
}

async function createFolder(): Promise<void> {
  if (creating.value || !current.value) return
  creating.value = true
  createError.value = null
  try {
    const created = await directoriesApi.create(current.value, newName.value)
    await load(created.path)
  } catch (err) {
    createError.value = createErrorText(err, t)
  } finally {
    creating.value = false
  }
}

function choose(): void {
  if (canSelect.value) pickerState.value?.resolve(current.value)
}
</script>

<template>
  <ModalShell :title="t('picker.title')" title-id="dir-picker-title" wide @close="pickerState?.resolve(null)">
    <div class="flex min-h-0 flex-col gap-3 overflow-y-auto px-5 pb-5">
      <p class="font-mono text-xs text-muted wrap-anywhere" :title="current" data-testid="picker-current">
        {{ current ? middleTruncate(current) : t('picker.drives') }}
      </p>

      <form class="flex gap-2" @submit.prevent="go">
        <button type="button" class="lm-btn lm-btn--icon" :disabled="!canGoUp || loading" :aria-label="t('picker.up')" :title="t('picker.up')" @click="up">
          <AppIcon name="arrowUp" :size="16" />
        </button>
        <input v-model="pathInput" class="lm-input min-w-0 flex-1 font-mono text-xs" spellcheck="false" autocomplete="off" :aria-label="t('picker.pathLabel')" />
        <button type="submit" class="lm-btn" :disabled="loading || !pathInput.trim()">{{ t('picker.go') }}</button>
      </form>

      <p v-if="error" class="flex items-center gap-1 text-xs text-danger" role="alert" data-testid="picker-error">
        <AppIcon name="alert" :size="12" class="flex-none" />{{ error }}
      </p>

      <div class="flex max-h-[min(24rem,45vh)] min-h-[10rem] flex-col overflow-hidden rounded-md hairline border-border" :aria-busy="loading">
        <ul
          role="listbox"
          tabindex="0"
          class="min-h-0 flex-1 overflow-y-auto outline-offset-[-2px]"
          :aria-label="t('picker.folders')"
          :aria-activedescendant="entries.length ? optionId(active) : undefined"
          @keydown="onListKey"
        >
          <li
            v-for="(entry, index) in entries"
            :id="optionId(index)"
            :key="entry.path"
            role="option"
            :aria-selected="index === active"
            class="lm-row flex min-h-control cursor-pointer items-center gap-2 px-3 text-sm"
            :class="index === active ? 'bg-accent-soft' : ''"
            @click="active = index"
            @dblclick="open(index)"
          >
            <AppIcon name="folder" :size="16" class="flex-none text-muted" />
            <span class="min-w-0 flex-1 truncate">{{ entry.name }}</span>
            <button type="button" tabindex="-1" class="lm-btn lm-btn--ghost lm-btn--icon lm-btn--sm flex-none" :aria-label="t('picker.openFolder', { name: entry.name })" @click.stop="open(index)">
              <AppIcon name="chevronRight" :size="14" />
            </button>
          </li>
          <li v-if="!entries.length && !loading" class="px-3 py-4 text-center text-sm text-muted" role="presentation">{{ t('picker.noFolders') }}</li>
        </ul>
      </div>

      <form v-if="newOpen" class="flex flex-col gap-1" novalidate @submit.prevent="createFolder">
        <label class="lm-label" for="dir-picker-new">{{ t('picker.newName') }}</label>
        <div class="flex gap-2">
          <input id="dir-picker-new" ref="newInput" v-model="newName" class="lm-input min-w-0 flex-1" autocomplete="off" spellcheck="false" :disabled="creating" :aria-invalid="!!createError" @input="createError = null" />
          <button type="submit" class="lm-btn" :disabled="creating || !newName.trim()">{{ t('picker.create') }}</button>
          <button type="button" class="lm-btn lm-btn--ghost" :disabled="creating" @click="newOpen = false">{{ t('common.cancel') }}</button>
        </div>
        <p v-if="createError" class="lm-error-text" role="alert" data-testid="picker-create-error">{{ createError }}</p>
      </form>

      <div class="lm-dialog-footer">
        <button type="button" class="lm-btn lm-btn--ghost mr-auto" :disabled="!current || loading || newOpen" @click="showNew">
          <AppIcon name="folderPlus" :size="16" />{{ t('picker.newFolder') }}
        </button>
        <button type="button" class="lm-btn" @click="pickerState?.resolve(null)">{{ t('common.cancel') }}</button>
        <button type="button" class="lm-btn lm-btn--primary" :disabled="!canSelect" data-testid="picker-select" @click="choose">{{ t('picker.select') }}</button>
      </div>
    </div>
  </ModalShell>
</template>
