<script setup lang="ts">
/**
 * Folder panel of the browse pages (library and recipes): header with New
 * folder, Collapse all and the view options (tree / list, include subfolders,
 * the folder actions of the selected folder), the pinned saved views, a
 * "Find a folder" box and the tree in its own scroll container. Tree or list is remembered across
 * libraries (`lm-ui.folders.view`). With `v-model:show-empty` (model
 * libraries) the view options offer "Show empty folders"; the page reloads the
 * tree with or without the folders that hold no model. `counts` (the folder
 * facet of the current filter, model libraries) adds a count to every row and
 * dims the folders without a match; with "Show empty folders" off those are
 * hidden too, so "empty" follows the filter (the selected folder and its
 * parents always stay). Without counts the tree is shown as the endpoint
 * returns it.
 */
import { computed, ref, watch } from 'vue'
import AppIcon from './AppIcon.vue'
import FolderTree from './FolderTree.vue'
import MenuButton, { type MenuEntry } from './MenuButton.vue'
import type { FolderCounts, FolderTree as FolderTreeData } from '@/api/types'
import type { MenuPoint } from '@/composables/useCardInteractions'
import type { SavedView } from '@/composables/useLibraryFilters'
import { flattenFolderTree } from '@/utils/modelActions'
import { readStorage, writeStorage } from '@/utils/storage'
import { t } from '@/i18n'

const FOLDER_VIEW_KEY = 'lm-ui.folders.view'

const props = withDefaults(
  defineProps<{
    id: string
    tree: FolderTreeData
    selected: string
    /** Folder actions of the selected folder (model libraries); the first one ('create') is also the New folder button. */
    actions?: MenuEntry[]
    /** Saved views, pinned above the tree (saved and deleted in the Filters flyout). */
    views?: SavedView[]
    /** Folder counts under the current filter; null while unknown (no counts shown). */
    counts?: FolderCounts | null
  }>(),
  { actions: () => [], views: () => [], counts: null },
)
const recursive = defineModel<boolean>('recursive', { required: true })
/** Unbound (recipes): the option is not offered. */
const showEmpty = defineModel<boolean | undefined>('showEmpty', { default: undefined })
const emit = defineEmits<{
  select: [path: string]
  menu: [path: string, point: MenuPoint, opener: HTMLElement | null]
  action: [id: string]
  'apply-view': [view: SavedView]
  close: []
}>()

const flat = ref(readStorage(FOLDER_VIEW_KEY) === 'list')
watch(flat, (value) => writeStorage(FOLDER_VIEW_KEY, value ? 'list' : 'tree'))

const query = ref('')
const expanded = ref<Map<string, boolean>>(new Map())

function toggle(path: string, open: boolean): void {
  expanded.value = new Map(expanded.value).set(path, open)
}

function collapseAll(): void {
  expanded.value = new Map(flattenFolderTree(props.tree).map((path) => [path, false]))
}

const canCreate = computed(() => props.actions.some((entry) => entry.id === 'create'))
const viewItems = computed<MenuEntry[]>(() => [
  { id: 'view:tree', label: t('folders.treeView'), checked: !flat.value },
  { id: 'view:list', label: t('folders.listView'), checked: flat.value },
  { id: 'view:recursive', label: t('folders.includeSubfolders'), checked: recursive.value, separator: true },
  ...(showEmpty.value === undefined ? [] : [{ id: 'view:empty', label: t('folders.showEmpty'), checked: showEmpty.value }]),
  ...props.actions.map((entry, index) => ({ ...entry, separator: index === 0 })),
])

function onViewItem(id: string): void {
  if (id === 'view:tree') flat.value = false
  else if (id === 'view:list') flat.value = true
  else if (id === 'view:recursive') recursive.value = !recursive.value
  else if (id === 'view:empty') showEmpty.value = !showEmpty.value
  else emit('action', id)
}

/** The tree without the folders that have no match, while "Show empty folders" is off and counts are known. */
function matchingTree(tree: FolderTreeData, counts: FolderCounts, parent: string): FolderTreeData {
  const kept: FolderTreeData = {}
  for (const [name, children] of Object.entries(tree)) {
    const path = parent ? `${parent}/${name}` : name
    if (counts[path]?.total || props.selected === path || props.selected.startsWith(`${path}/`)) kept[name] = matchingTree(children, counts, path)
  }
  return kept
}

const shownTree = computed(() => (showEmpty.value === false && props.counts ? matchingTree(props.tree, props.counts, '') : props.tree))
const rootCount = computed(() => props.counts?.['']?.total ?? (props.counts ? 0 : null))

const empty = computed(() => !!query.value.trim() && !flattenFolderTree(shownTree.value).some((path) => path.toLowerCase().includes(query.value.trim().toLowerCase())))
const headerButton = 'lm-btn lm-btn--ghost lm-btn--icon lm-btn--sm'
</script>

<template>
  <aside
    :id="id"
    class="flex h-full w-folders max-w-full flex-none flex-col hairline-r border-border bg-surface"
    :aria-label="t('library.folders')"
  >
    <div class="flex items-center gap-1 px-3 pt-3 pb-2">
      <h2 class="min-w-0 flex-1 text-sm font-bold">{{ t('library.folders') }}</h2>
      <button v-if="canCreate" type="button" :class="headerButton" :aria-label="t('folders.newShort')" :title="t('folders.newShort')" @click="emit('action', 'create')">
        <AppIcon name="folderPlus" :size="16" />
      </button>
      <button type="button" :class="headerButton" :aria-label="t('folders.collapseAll')" :title="t('folders.collapseAll')" :disabled="flat" @click="collapseAll">
        <AppIcon name="collapse" :size="16" />
      </button>
      <MenuButton :label="t('folders.viewOptions')" icon="sliders" compact align="right" :button-class="headerButton" :items="viewItems" @select="onViewItem" />
      <button type="button" :class="headerButton" :aria-label="t('library.hideFolders')" :title="t('library.hideFolders')" @click="emit('close')">
        <AppIcon name="close" :size="14" />
      </button>
    </div>
    <section v-if="views.length" class="mx-2 mb-2 hairline-b border-border pb-2" :aria-labelledby="`${id}-views`" data-testid="pinned-views">
      <h3 :id="`${id}-views`" class="lm-overline px-2 pb-1">{{ t('views.title') }}</h3>
      <div class="max-h-[9.5rem] overflow-y-auto">
        <button
          v-for="saved in views"
          :key="saved.name"
          type="button"
          class="lm-row flex h-[1.875rem] w-full cursor-pointer items-center gap-2 px-2 text-sm"
          :aria-label="t('views.apply', { name: saved.name })"
          @click="emit('apply-view', saved)"
        >
          <AppIcon name="filter" :size="14" class="flex-none text-muted" /><span class="min-w-0 flex-1 truncate text-left">{{ saved.name }}</span>
        </button>
      </div>
    </section>
    <label class="mx-3 mb-2 flex items-center gap-2 rounded-md hairline border-field-border bg-field px-2 text-muted focus-within:border-field-border-hover">
      <AppIcon name="search" :size="14" />
      <span class="sr-only">{{ t('folders.find') }}</span>
      <input v-model="query" type="search" class="h-control-sm min-w-0 flex-1 bg-transparent text-sm text-fg outline-none placeholder:text-placeholder" :placeholder="t('folders.find')" autocomplete="off" />
    </label>
    <div class="min-h-0 flex-1 overflow-y-auto px-2 pb-3">
      <button
        type="button"
        class="lm-row lm-row--nav flex h-[1.875rem] w-full cursor-pointer items-center gap-2 px-2 text-sm"
        :class="{ 'is-selected': !selected }"
        @click="emit('select', '')"
      >
        <AppIcon name="grid" :size="15" /><span class="min-w-0 flex-1 truncate text-left">{{ t('library.allFolders') }}</span>
        <span v-if="rootCount" class="flex-none pr-1 font-mono text-xs text-muted tabular-nums" data-folder-count>{{ rootCount.toLocaleString() }}</span>
      </button>
      <FolderTree
        :tree="shownTree"
        :selected="selected"
        :expanded="expanded"
        :flat="flat"
        :query="query"
        :counts="counts"
        :recursive="recursive"
        :label="t('library.folders')"
        @select="emit('select', $event)"
        @toggle="toggle"
        @menu="(path, point, opener) => emit('menu', path, point, opener)"
      />
      <p v-if="empty" class="px-2 py-3 text-sm text-muted">{{ t('folders.noMatch') }}</p>
    </div>
  </aside>
</template>
