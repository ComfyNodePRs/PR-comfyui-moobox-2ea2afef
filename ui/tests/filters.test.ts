/**
 * Filter state of the library pages (useLibraryFilters) after the shell
 * redesign: every new scope / filter reaches the reload signature and the list
 * query, excluded licence states count as filters, Clear all resets them,
 * search fields and "include subfolders" are remembered, saved views are
 * validated on read and migrated from the earlier filter presets.
 */
import { beforeEach, describe, expect, it } from 'vitest'
import { modelListParams } from '@/api/endpoints'
import { legacyPresetsKey, readViews, useLibraryFilters, viewsKey } from '@/composables/useLibraryFilters'
import { LIBRARIES } from '@/config/libraries'

beforeEach(() => localStorage.clear())

function setup() {
  const filters = useLibraryFilters(LIBRARIES.loras)
  const params = () => modelListParams({ page: 1, pageSize: 60, ...filters.modelQuery() })
  return { filters, state: filters.state, params }
}

/** Runs `change` and returns whether the signature and the list parameters both changed. */
function changes(context: ReturnType<typeof setup>, change: () => void): boolean {
  const signature = context.filters.signature.value
  const params = JSON.stringify(context.params())
  change()
  return context.filters.signature.value !== signature && JSON.stringify(context.params()) !== params
}

describe('library filters: signature and list query', () => {
  it('a folder and "Include subfolders" (W1)', () => {
    const context = setup()
    expect(changes(context, () => (context.state.folder = 'styles'))).toBe(true)
    expect(context.params()).toMatchObject({ folder: 'styles', recursive: 'true' })
    expect(changes(context, () => (context.state.recursive = false))).toBe(true)
    expect(context.params().recursive).toBe('false')
  })

  it('the Creator search field while searching (W3)', () => {
    const context = setup()
    context.state.search = 'ink'
    expect(changes(context, () => (context.state.searchIn = { ...context.state.searchIn, creator: true }))).toBe(true)
    expect(context.params().search_creator).toBe('true')
  })

  it('Any / All with several tags', () => {
    const context = setup()
    context.state.tags = ['style', 'anime']
    expect(changes(context, () => (context.state.tagLogic = 'all'))).toBe(true)
    expect(context.params().tag_logic).toBe('all')
  })

  it('a model type', () => {
    const context = setup()
    expect(changes(context, () => context.filters.toggle('modelTypes', 'LoCon'))).toBe(true)
    expect(context.params().model_type).toEqual(['LoCon'])
  })

  it('each licence state, included and excluded (W2)', () => {
    const context = setup()
    expect(changes(context, () => (context.state.creditRequired = true))).toBe(true)
    expect(context.params().credit_required).toBe('true')
    expect(changes(context, () => (context.state.creditRequired = false))).toBe(true)
    expect(context.params().credit_required).toBe('false')
    expect(changes(context, () => (context.state.allowSelling = false))).toBe(true)
    expect(context.params().allow_selling_generated_content).toBe('false')
    expect(changes(context, () => (context.state.allowSelling = null))).toBe(true)
    expect(context.params().allow_selling_generated_content).toBeUndefined()
  })

  it('a letter (first_letter, every library)', () => {
    const context = setup()
    expect(context.params().first_letter).toBeUndefined()
    expect(changes(context, () => (context.state.letter = 'B'))).toBe(true)
    expect(context.params().first_letter).toBe('B')
    expect(changes(context, () => (context.state.letter = ''))).toBe(true)
    expect(context.params().first_letter).toBeUndefined()
  })
})

describe('library filters: chips, count and clearing', () => {
  it('shows an excluded licence as a removable chip and counts it in the flyout badge', () => {
    const { filters, state } = setup()
    state.creditRequired = false
    state.allowSelling = false
    expect(filters.chips.value.map((chip) => chip.label)).toEqual(['No credit required', 'Selling not allowed'])
    expect(filters.panelCount.value).toBe(2)
    filters.chips.value[0].remove()
    expect(state.creditRequired).toBeNull()
    expect(filters.panelCount.value).toBe(1)
  })

  it('has one chip per new scope or filter and Clear all resets them', () => {
    const { filters, state } = setup()
    Object.assign(state, {
      search: 'ink',
      folder: 'styles',
      recursive: false,
      letter: 'A',
      tags: ['a', 'b'],
      tagLogic: 'all',
      modelTypes: ['DoRA'],
      creditRequired: true,
      allowSelling: true,
    })
    expect(filters.chips.value.map((chip) => chip.key)).toEqual([
      'search',
      'folder',
      'recursive',
      'letter',
      'tag:a',
      'tag:b',
      'taglogic',
      'type:DoRA',
      'creditRequired',
      'allowSelling',
    ])
    filters.clear()
    expect(filters.chips.value).toEqual([])
    expect(state).toMatchObject({ search: '', folder: '', recursive: true, letter: '', tagLogic: 'any', modelTypes: [], creditRequired: null, allowSelling: null })
  })

  it('library health flags: list parameter, chips, flyout count, Clear all', () => {
    const filters = useLibraryFilters({ ...LIBRARIES.loras, searchTokens: true })
    const context = { filters, state: filters.state, params: () => modelListParams({ page: 1, pageSize: 60, ...filters.modelQuery() }) }
    const { state } = context
    expect(context.params().health).toBeUndefined()
    expect(changes(context, () => filters.toggleHealth('no_preview'))).toBe(true)
    expect(changes(context, () => filters.toggleHealth('never_used'))).toBe(true)
    expect(context.params().health).toEqual(['no_preview', 'never_used'])
    expect(filters.chips.value.map((chip) => chip.label)).toEqual(['No preview', 'Never used'])
    expect(filters.panelCount.value).toBe(2)
    // A `no:` token adds to the flags without a duplicate.
    state.search = 'no:preview no:hash'
    expect(context.params().health).toEqual(['no_preview', 'never_used', 'no_hash'])
    filters.chips.value.find((chip) => chip.key === 'health:never_used')!.remove()
    expect(state.health).toEqual(['no_preview'])
    filters.clearPanel()
    expect(state.health).toEqual([])
    expect(state.search).toBe('no:preview no:hash')
    filters.toggleHealth('no_hash')
    filters.clear()
    expect(state.health).toEqual([])
    expect(context.params().health).toBeUndefined()
  })

  it("the flyout's Clear all keeps the scope (search, folder, letter)", () => {
    const { filters, state } = setup()
    Object.assign(state, { search: 'ink', folder: 'styles', letter: 'A', modelTypes: ['DoRA'], favoritesOnly: true })
    filters.clearPanel()
    expect(state).toMatchObject({ search: 'ink', folder: 'styles', letter: 'A', modelTypes: [], favoritesOnly: false })
  })
})

describe('library filters: persistence', () => {
  it('remembers the search fields and "Include subfolders" per library, validated on read', async () => {
    const { state } = setup()
    state.searchIn = { ...state.searchIn, tags: true }
    state.recursive = false
    await Promise.resolve()
    const stored = JSON.parse(localStorage.getItem('lm-ui.library.loras') ?? '{}')
    expect(stored).toMatchObject({ searchIn: { tags: true, filename: true }, recursive: false })
    expect(useLibraryFilters(LIBRARIES.loras).state).toMatchObject({ recursive: false, searchIn: { tags: true } })
    expect(useLibraryFilters(LIBRARIES.checkpoints).state.recursive).toBe(true)

    localStorage.setItem('lm-ui.library.loras', JSON.stringify({ searchIn: { tags: 'yes', creator: true }, recursive: 'no' }))
    const reread = useLibraryFilters(LIBRARIES.loras).state
    expect(reread.searchIn).toEqual({ filename: true, modelname: true, tags: false, creator: true, triggerWords: false })
    expect(reread.recursive).toBe(true)
  })

  it('saves, applies and deletes saved views (filters, folder, search, sort, layout); malformed stored views are dropped', () => {
    const { filters, state } = setup()
    Object.assign(state, { baseModels: ['SDXL'], tags: ['a', 'b'], tagLogic: 'all', creditRequired: false, folder: 'styles', search: 'ink' })
    filters.sort.value = 'date:desc'
    filters.view.value = 'list'
    filters.saveView('  Strict SDXL ')
    expect(readViews('loras')).toEqual([
      {
        name: 'Strict SDXL',
        filters: expect.objectContaining({ baseModels: ['SDXL'], tags: ['a', 'b'], tagLogic: 'all', creditRequired: false }),
        folder: 'styles',
        search: 'ink',
        sort: 'date:desc',
        view: 'list',
      },
    ])
    filters.clear()
    filters.sort.value = 'name:asc'
    filters.view.value = 'grid'
    filters.applyView(filters.views.value[0])
    expect(state).toMatchObject({ baseModels: ['SDXL'], tags: ['a', 'b'], tagLogic: 'all', creditRequired: false, folder: 'styles', search: 'ink' })
    expect([filters.sort.value, filters.view.value]).toEqual(['date:desc', 'list'])
    const removed = filters.deleteView('Strict SDXL')
    expect(readViews('loras')).toEqual([])
    // Undo of the delete toast puts it back.
    filters.restoreView(removed!)
    expect(readViews('loras').map((saved) => saved.name)).toEqual(['Strict SDXL'])
    expect(filters.deleteView('missing')).toBeUndefined()
    filters.deleteView('Strict SDXL')

    const okFilters = { baseModels: [], tags: [], tagLogic: 'any', modelTypes: [], creditRequired: null, allowSelling: true, favoritesOnly: false, updatesOnly: false }
    localStorage.setItem(
      viewsKey('loras'),
      JSON.stringify([
        { name: 'ok', filters: okFilters, folder: 3, sort: 'nope', view: 'masonry' },
        { name: 'bad logic', filters: { ...okFilters, tagLogic: 'some' } },
        { name: '', filters: {} },
        'junk',
      ]),
    )
    // Invalid optional fields fall back; an unknown sort is ignored when the view is applied.
    expect(readViews('loras')).toEqual([{ name: 'ok', filters: okFilters, folder: '', search: '', sort: 'nope', view: null }])
    filters.applyView(readViews('loras')[0])
    expect(filters.sort.value).toBe('date:desc')
    localStorage.setItem(viewsKey('loras'), '{not json')
    expect(readViews('loras')).toEqual([])
  })

  it('saved views keep the health flags; views without them (or with unknown ones) still load', () => {
    const { filters, state } = setup()
    filters.toggleHealth('no_metadata')
    filters.saveView('Needs metadata')
    filters.clear()
    filters.applyView(readViews('loras')[0])
    expect(state.health).toEqual(['no_metadata'])

    const okFilters = { baseModels: [], tags: [], tagLogic: 'any', modelTypes: [], creditRequired: null, allowSelling: null, favoritesOnly: false, updatesOnly: false }
    localStorage.setItem(viewsKey('loras'), JSON.stringify([{ name: 'old', filters: okFilters }, { name: 'odd', filters: { ...okFilters, health: ['no_hash', 'bogus', 3] } }]))
    const [old, odd] = readViews('loras')
    expect(old.filters.health).toBeUndefined()
    expect(odd.filters.health).toEqual(['no_hash'])
    filters.applyView(old)
    expect(state.health).toEqual([])
  })

  it('migrates filter presets of earlier versions to saved views once', () => {
    const presetFilters = { baseModels: ['Flux'], tags: [], tagLogic: 'any', modelTypes: [], creditRequired: null, allowSelling: null, favoritesOnly: true, updatesOnly: false }
    localStorage.setItem(legacyPresetsKey('loras'), JSON.stringify([{ name: 'Flux favs', filters: presetFilters }, 'junk']))
    const { filters, state } = setup()
    expect(filters.views.value).toEqual([{ name: 'Flux favs', filters: presetFilters, folder: '', search: '', sort: null, view: null }])
    expect(localStorage.getItem(legacyPresetsKey('loras'))).toBeNull()
    expect(readViews('loras').map((saved) => saved.name)).toEqual(['Flux favs'])
    // A migrated preset keeps the current sort and layout.
    filters.sort.value = 'date:desc'
    filters.view.value = 'list'
    filters.applyView(filters.views.value[0])
    expect(state).toMatchObject({ baseModels: ['Flux'], favoritesOnly: true })
    expect([filters.sort.value, filters.view.value]).toEqual(['date:desc', 'list'])
  })
})
