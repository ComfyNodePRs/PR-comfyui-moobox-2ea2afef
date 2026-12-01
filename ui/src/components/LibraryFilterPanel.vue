<script setup lang="ts">
/**
 * Groups of the Filters flyout (and of the phone sheet): saved views (save,
 * apply, delete; the folder panel pins the same list), base model,
 * tags (with Any / All), model type, licence (two three-way choices), library
 * health (with facet counts), then the page's extra checkboxes (slot). Every option is a native checkbox or
 * radio. Pure view: the selection lives in useLibraryFilters. The tag group
 * gets a small text filter once it has more than a handful of tags.
 */
import { computed, ref } from 'vue'
import AppIcon from './AppIcon.vue'
import type { HealthFlag } from '@/api/types'
import type { SavedView, TagLogic, Tristate } from '@/composables/useLibraryFilters'
import { t, type MessageKey } from '@/i18n'

export type FilterField = 'baseModels' | 'tags' | 'modelTypes'
export type LicenceField = 'creditRequired' | 'allowSelling'

export interface FilterGroup {
  field: FilterField
  title: MessageKey
  entries: { name: string; count: number }[]
}

/** One Library health option; `count` null while the health facet is unknown. */
export interface HealthOption {
  flag: HealthFlag
  count: number | null
}

const TAG_FILTER_MIN = 8

const props = withDefaults(
  defineProps<{
    groups: FilterGroup[]
    selected: Record<FilterField, string[]> & { tagLogic: TagLogic; health?: HealthFlag[] } & Record<LicenceField, Tristate>
    idPrefix: string
    /** The list endpoint takes `tag_logic` (model libraries). */
    tagLogic?: boolean
    /** The list endpoint takes the licence flags (model libraries). */
    licence?: boolean
    /** Saved views; absent = no saved-views group. */
    views?: SavedView[]
    /** Library health options (model libraries); absent = no health group. */
    health?: HealthOption[]
  }>(),
  { tagLogic: false, licence: false, views: undefined, health: undefined },
)
const emit = defineEmits<{
  toggle: [field: FilterField, name: string]
  'tag-logic': [value: TagLogic]
  licence: [field: LicenceField, value: Tristate]
  health: [flag: HealthFlag]
  'apply-view': [view: SavedView]
  'save-view': [name: string]
  'delete-view': [name: string]
}>()
defineSlots<{ default?(): unknown }>()

const tagQuery = ref('')
const viewName = ref('')

const shown = computed(() =>
  props.groups.map((group) => {
    const query = tagQuery.value.trim().toLowerCase()
    const entries = group.field === 'tags' && query ? group.entries.filter((entry) => entry.name.toLowerCase().includes(query)) : group.entries
    return { ...group, entries, searchable: group.field === 'tags' && group.entries.length >= TAG_FILTER_MIN }
  }),
)

const LICENCE: { field: LicenceField; label: MessageKey }[] = [
  { field: 'creditRequired', label: 'filters.creditRequired' },
  { field: 'allowSelling', label: 'filters.sellingAllowed' },
]
const TAG_LOGICS: TagLogic[] = ['any', 'all']
const TRISTATE: { value: Tristate; label: MessageKey }[] = [
  { value: null, label: 'filters.any' },
  { value: true, label: 'filters.yes' },
  { value: false, label: 'filters.no' },
]

function saveView(): void {
  if (!viewName.value.trim()) return
  emit('save-view', viewName.value)
  viewName.value = ''
}

const groupClass = 'grid gap-2 hairline-b border-border pb-4 last:border-b-0 last:pb-0'
const optionClass = 'lm-check lm-row min-h-control-sm min-w-0 px-2 text-sm phone:min-h-touch'
</script>

<template>
  <div class="grid gap-4">
    <section v-if="views" :class="groupClass" :aria-labelledby="`${idPrefix}-views-title`">
      <h3 :id="`${idPrefix}-views-title`" class="lm-overline">{{ t('views.title') }}</h3>
      <ul v-if="views.length" class="flex flex-wrap gap-1">
        <li v-for="saved in views" :key="saved.name" class="lm-chip gap-1 pr-1">
          <button type="button" class="cursor-pointer" :aria-label="t('views.apply', { name: saved.name })" @click="emit('apply-view', saved)">
            {{ saved.name }}
          </button>
          <button type="button" class="lm-icon-btn" :aria-label="t('views.delete', { name: saved.name })" @click="emit('delete-view', saved.name)">
            <AppIcon name="close" :size="12" />
          </button>
        </li>
      </ul>
      <p v-else class="text-sm text-muted">{{ t('views.none') }}</p>
      <form class="flex gap-2" @submit.prevent="saveView">
        <input
          v-model="viewName"
          type="text"
          class="lm-input h-control-sm min-w-0 flex-1 text-sm phone:min-h-touch"
          :aria-label="t('views.name')"
          :placeholder="t('views.name')"
          autocomplete="off"
        />
        <button type="submit" class="lm-btn lm-btn--sm flex-none phone:min-h-touch" :disabled="!viewName.trim()">{{ t('views.save') }}</button>
      </form>
    </section>

    <section v-for="group in shown" :key="group.field" :class="groupClass">
      <div class="flex items-center justify-between gap-3">
        <h3 class="lm-overline">{{ t(group.title) }}</h3>
        <fieldset v-if="group.field === 'tags' && tagLogic" class="lm-seg lm-seg--sm">
          <legend class="sr-only">{{ t('filters.tagLogic') }}</legend>
          <label v-for="value in TAG_LOGICS" :key="value">
            <input
              type="radio"
              class="peer sr-only"
              :name="`${idPrefix}-tag-logic`"
              :checked="selected.tagLogic === value"
              @change="emit('tag-logic', value)"
            />
            <span class="lm-seg__opt">{{ t(value === 'any' ? 'filters.tagAny' : 'filters.tagAll') }}</span>
          </label>
        </fieldset>
      </div>
      <input
        v-if="group.searchable"
        :id="`${idPrefix}-tag-filter`"
        v-model="tagQuery"
        type="search"
        class="lm-input h-control-sm w-full min-w-0 text-xs phone:min-h-touch"
        :aria-label="t('library.tagFilter')"
        :placeholder="t('library.tagFilter')"
        autocomplete="off"
      />
      <div class="grid max-h-[10rem] grid-cols-2 gap-x-1 overflow-y-auto phone:max-h-[14rem]" role="group" :aria-label="t(group.title)">
        <label v-for="entry in group.entries" :key="entry.name" :class="optionClass">
          <input type="checkbox" :checked="selected[group.field].includes(entry.name)" @change="emit('toggle', group.field, entry.name)" />
          <span class="min-w-0 flex-1 truncate" :title="entry.name">{{ entry.name }}</span>
          <span class="text-xs text-muted tabular-nums">{{ entry.count }}</span>
        </label>
      </div>
      <p v-if="!group.entries.length" class="text-sm text-muted">{{ group.searchable ? t('library.tagFilterNone') : t('common.none') }}</p>
    </section>

    <section v-if="licence" :class="groupClass">
      <h3 class="lm-overline">{{ t('filters.licence') }}</h3>
      <fieldset v-for="row in LICENCE" :key="row.field" class="flex items-center justify-between gap-3 px-2">
        <legend class="float-left text-sm">{{ t(row.label) }}</legend>
        <div class="lm-seg lm-seg--sm">
          <label v-for="option in TRISTATE" :key="String(option.value)">
            <input
              type="radio"
              class="peer sr-only"
              :name="`${idPrefix}-${row.field}`"
              :checked="selected[row.field] === option.value"
              @change="emit('licence', row.field, option.value)"
            />
            <span class="lm-seg__opt">{{ t(option.label) }}</span>
          </label>
        </div>
      </fieldset>
    </section>

    <section v-if="health" :class="groupClass" data-testid="health-filter-group">
      <h3 :id="`${idPrefix}-health-title`" class="lm-overline">{{ t('filters.health') }}</h3>
      <div class="grid grid-cols-2 gap-x-1" role="group" :aria-labelledby="`${idPrefix}-health-title`">
        <label v-for="option in health" :key="option.flag" :class="optionClass">
          <input type="checkbox" :checked="!!selected.health?.includes(option.flag)" @change="emit('health', option.flag)" />
          <span class="min-w-0 flex-1 truncate">{{ t(`filters.health.${option.flag}` as MessageKey) }}</span>
          <span v-if="option.count !== null" class="text-xs text-muted tabular-nums">{{ option.count }}</span>
        </label>
      </div>
    </section>

    <div class="flex flex-wrap gap-4 [&_label]:inline-flex [&_label]:items-center [&_label]:gap-2 phone:[&_label]:min-h-touch">
      <slot />
    </div>
  </div>
</template>
