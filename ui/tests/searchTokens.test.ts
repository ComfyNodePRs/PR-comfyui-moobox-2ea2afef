/**
 * Search tokens (Phase 8, idea #9): the pure parser, the list query and chips
 * they produce through useLibraryFilters, and their completion in
 * SearchCombobox.
 */
import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { modelListParams } from '@/api/endpoints'
import { setFetch } from '@/api/http'
import SearchCombobox from '@/components/SearchCombobox.vue'
import { useLibraryFilters } from '@/composables/useLibraryFilters'
import { LIBRARIES } from '@/config/libraries'
import { formatToken, parseRange, parseSearchTokens, removeSearchToken, tokenCompletions, tokenFilters } from '@/utils/searchTokens'

const brief = (input: string) => {
  const parsed = parseSearchTokens(input)
  return { tokens: parsed.tokens.map((token) => formatToken(token.key, token.value, token.negated)), text: parsed.text }
}

describe('parseSearchTokens', () => {
  it('splits the known keys from the free text', () => {
    expect(brief('anime base:SDXL tag:style type:locon folder:styles/ink fav:yes update:true')).toEqual({
      tokens: ['base:SDXL', 'tag:style', 'type:locon', 'folder:styles/ink', 'fav:yes', 'update:true'],
      text: 'anime',
    })
  })

  it('reads quoted values, negated tags and case-insensitive keys', () => {
    expect(brief('TAG:"film grain" -tag:nsfw  portrait')).toEqual({ tokens: ['tag:"film grain"', '-tag:nsfw'], text: 'portrait' })
    // An unclosed quote runs to the end of the input.
    expect(brief('base:"Flux.1 D')).toEqual({ tokens: ['base:"Flux.1 D"'], text: '' })
  })

  it('keeps unknown keys, empty values, other negations, other flag values and invalid used: / size: / no: values as free text', () => {
    expect(brief('style:ink base: -base:SD15 fav:no update:maybe used:30d size:big no:tags -no:preview -used:0 http://x')).toEqual({
      tokens: [],
      text: 'style:ink base: -base:SD15 fav:no update:maybe used:30d size:big no:tags -no:preview -used:0 http://x',
    })
  })

  it('reads used:, size: and no: tokens', () => {
    expect(brief('used:0 ink size:>200 no:Preview no:triggers used:2..10 size:100mb..2gb')).toEqual({
      tokens: ['used:0', 'size:>200', 'no:Preview', 'no:triggers', 'used:2..10', 'size:100mb..2gb'],
      text: 'ink',
    })
  })

  it('records each token range, so one token can be removed', () => {
    const input = 'anime tag:style   base:SDXL'
    const [tag] = parseSearchTokens(input).tokens
    expect(input.slice(tag.start, tag.end)).toBe('tag:style')
    expect(removeSearchToken(input, tag)).toBe('anime base:SDXL')
  })
})

describe('tokenFilters', () => {
  it('maps the tokens to the list fields, with the stored spelling of known values', () => {
    const { tokens } = parseSearchTokens('base:sdxl base:SDXL tag:Style -tag:NSFW type:locon folder:/styles/ fav:1 update:on')
    expect(tokenFilters(tokens, { base: ['SDXL', 'Flux.1 D'], type: ['LoCon'], folder: ['styles'] })).toEqual({
      baseModels: ['SDXL'],
      tags: ['style'],
      excludeTags: ['nsfw'],
      modelTypes: ['LoCon'],
      folder: 'styles',
      favoritesOnly: true,
      updatesOnly: true,
      usedMin: null,
      usedMax: null,
      sizeMin: null,
      sizeMax: null,
      health: [],
    })
  })

  it('maps used:, size: (last one wins) and no: tokens', () => {
    const { tokens } = parseSearchTokens('used:>5 used:2..10 size:<1gb no:preview no:PREVIEW no:metadata no:hash no:triggers')
    expect(tokenFilters(tokens)).toMatchObject({
      usedMin: 2,
      usedMax: 10,
      sizeMin: null,
      sizeMax: 1024 ** 3 - 1,
      health: ['no_preview', 'no_metadata', 'no_hash', 'no_trigger_words'],
    })
    expect(tokenFilters(parseSearchTokens('used:0').tokens)).toMatchObject({ usedMin: 0, usedMax: 0, health: [] })
  })
})

describe('parseRange', () => {
  const MB = 1024 ** 2
  it.each([
    ['0', 'count', { min: 0, max: 0 }],
    ['7', 'count', { min: 7, max: 7 }],
    ['>5', 'count', { min: 6, max: null }],
    ['>=5', 'count', { min: 5, max: null }],
    ['<3', 'count', { min: null, max: 2 }],
    ['<=3', 'count', { min: null, max: 3 }],
    ['2..10', 'count', { min: 2, max: 10 }],
    ['4..4', 'count', { min: 4, max: 4 }],
    ['>200', 'bytes', { min: 200 * MB + 1, max: null }],
    ['>=200MB', 'bytes', { min: 200 * MB, max: null }],
    ['<1.5gb', 'bytes', { min: null, max: 1.5 * 1024 * MB - 1 }],
    ['<=512kb', 'bytes', { min: null, max: 512 * 1024 }],
    ['100mb..2gb', 'bytes', { min: 100 * MB, max: 2048 * MB }],
    ['100..2gb', 'bytes', { min: 100 * MB, max: 2048 * MB }],
    ['.5gb..1gb', 'bytes', { min: 512 * MB, max: 1024 * MB }],
  ] as const)('%s (%s)', (value, unit, expected) => {
    expect(parseRange(value, unit)).toEqual(expected)
  })

  it.each([
    ['', 'count'],
    ['abc', 'count'],
    ['1.5', 'count'],
    ['-1', 'count'],
    ['<0', 'count'],
    ['10..2', 'count'],
    ['1..2..3', 'count'],
    ['2..', 'count'],
    ['..10', 'count'],
    ['>', 'count'],
    ['=5', 'count'],
    ['5kb', 'count'],
    ['200', 'bytes'],
    ['200tb', 'bytes'],
    ['>1.', 'bytes'],
    ['2gb..100mb', 'bytes'],
    ['<0mb', 'bytes'],
  ] as const)('rejects %j (%s)', (value, unit) => {
    expect(parseRange(value, unit)).toBeNull()
  })
})

describe('tokenCompletions', () => {
  const values = { base: ['SDXL', 'SD 1.5', 'Flux.1 D'], tag: ['style', 'film grain'], folder: ['styles', 'styles/ink'] }

  it('completes a key prefix (only tag: after a minus)', () => {
    expect(tokenCompletions('anime ba', values)).toEqual([{ label: 'base:', text: 'anime base:' }])
    expect(tokenCompletions('f', values).map((option) => option.label)).toEqual(['folder:', 'fav:'])
    expect(tokenCompletions('-t', values).map((option) => option.label)).toEqual(['-tag:'])
    expect(tokenCompletions('-b', values)).toEqual([])
  })

  it('completes values: prefix matches first, then substring matches; values with spaces are quoted', () => {
    expect(tokenCompletions('base:sd', values).map((option) => option.label)).toEqual(['base:SDXL', 'base:"SD 1.5"'])
    expect(tokenCompletions('x tag:gr', values)).toEqual([{ label: 'tag:"film grain"', text: 'x tag:"film grain" ' }])
    expect(tokenCompletions('fav:', values).map((option) => option.label)).toEqual(['fav:yes'])
    expect(tokenCompletions('anime ', values)).toEqual([])
  })

  it('completes used:, size: and no: with fixed values; an operator waits for its number', () => {
    expect(tokenCompletions('u', values).map((option) => option.label)).toEqual(['update:', 'used:'])
    expect(tokenCompletions('ink used:', values)).toEqual([
      { label: 'used:0', text: 'ink used:0 ' },
      { label: 'used:>', text: 'ink used:>' },
    ])
    expect(tokenCompletions('size:', values)).toEqual([{ label: 'size:>', text: 'size:>' }])
    expect(tokenCompletions('no:', values).map((option) => option.label)).toEqual(['no:preview', 'no:hash', 'no:metadata', 'no:triggers'])
    expect(tokenCompletions('no:me', values)).toEqual([{ label: 'no:metadata', text: 'no:metadata ' }])
    expect(tokenCompletions('used:>5', values)).toEqual([])
    expect(tokenCompletions('-n', values)).toEqual([])
  })
})

describe('search tokens in the library filters', () => {
  beforeEach(() => localStorage.clear())

  function setup() {
    const filters = useLibraryFilters({ ...LIBRARIES.loras, searchTokens: true })
    filters.tokenValues.value = { base: ['SDXL'], type: ['LoCon'] }
    return { filters, params: () => modelListParams({ page: 1, pageSize: 60, ...filters.modelQuery() }) }
  }

  it('sends the tokens as list parameters and only the free text as the search', () => {
    const { filters, params } = setup()
    filters.state.search = 'anime base:sdxl tag:style -tag:nsfw type:locon folder:styles fav:yes update:yes'
    expect(params()).toMatchObject({
      search: 'anime',
      base_model: ['SDXL'],
      tag_include: ['style'],
      tag_exclude: ['nsfw'],
      model_type: ['LoCon'],
      folder: 'styles',
      recursive: 'true',
      favorites_only: 'true',
      update_available_only: 'true',
    })
  })

  it('sends used:, size: and no: tokens as health and range parameters', () => {
    const { filters, params } = setup()
    filters.state.search = 'ink used:0 size:100mb..2gb no:preview no:hash'
    expect(params()).toMatchObject({
      search: 'ink',
      used_min: 0,
      used_max: 0,
      size_min: 100 * 1024 ** 2,
      size_max: 2 * 1024 ** 3,
      health: ['no_preview', 'no_hash'],
    })
    expect(filters.chips.value.map((chip) => chip.label)).toEqual(['Search: ink', 'used:0', 'size:100mb..2gb', 'no:preview', 'no:hash'])
    filters.clear()
    expect(params()).toMatchObject({ health: undefined, used_min: undefined, used_max: undefined, size_min: undefined, size_max: undefined })
  })

  it('merges tokens with the panel filters without duplicates', () => {
    const { filters, params } = setup()
    filters.state.baseModels = ['SDXL']
    filters.state.tags = ['ink']
    filters.state.search = 'base:SDXL tag:style'
    expect(params()).toMatchObject({ search: undefined, base_model: ['SDXL'], tag_include: ['ink', 'style'] })
    expect(params().tag_exclude).toBeUndefined()
  })

  it('shows each token as a removable chip next to the free-text chip; Clear all clears them', () => {
    const { filters } = setup()
    filters.state.search = 'anime tag:style base:SDXL'
    expect(filters.chips.value.map((chip) => chip.label)).toEqual(['Search: anime', 'tag:style', 'base:SDXL'])
    filters.chips.value[1].remove()
    expect(filters.state.search).toBe('anime base:SDXL')
    // Removing the free text keeps the tokens.
    filters.chips.value[0].remove()
    expect(filters.state.search).toBe('base:SDXL')
    expect(filters.chips.value.map((chip) => chip.label)).toEqual(['base:SDXL'])
    filters.clear()
    expect(filters.state.search).toBe('')
    expect(filters.chips.value).toEqual([])
  })

  it('reloads when a token resolves to another spelling', () => {
    const { filters } = setup()
    filters.state.search = 'base:flux'
    const before = filters.signature.value
    filters.tokenValues.value = { base: ['Flux.1 D', 'FLUX'] }
    expect(filters.signature.value).not.toBe(before)
  })

  it('the recipes page (no searchTokens) keeps the whole text as the search', () => {
    const filters = useLibraryFilters({ ...LIBRARIES.loras, prefix: 'recipes' })
    filters.state.search = 'tag:style'
    expect(filters.modelQuery().search).toBe('tag:style')
    expect(filters.chips.value.map((chip) => chip.label)).toEqual(['Search: tag:style'])
  })
})

describe('search token completion in SearchCombobox', () => {
  beforeEach(() => {
    setFetch(async () => new Response(JSON.stringify({ success: true, items: [], tags: [] }), { status: 200, headers: { 'Content-Type': 'application/json' } }))
  })
  afterEach(() => {
    setFetch(null)
    document.body.innerHTML = ''
  })

  it('offers keys, then values, and picking one edits the text without committing', async () => {
    const wrapper = mount(SearchCombobox, {
      props: {
        id: 'box',
        scope: 'loras',
        modelValue: '',
        placeholder: 'Search',
        label: 'Search LoRAs',
        tokenValues: { base: ['SDXL', 'Flux.1 D'] },
        'onUpdate:modelValue': (value: string) => wrapper.setProps({ modelValue: value }),
      },
      attachTo: document.body,
    })
    const input = wrapper.get('input')
    await input.setValue('anime b')
    await flushPromises()
    const listbox = wrapper.get('[role="listbox"]')
    expect(listbox.text()).toContain('Filters')
    expect(listbox.text()).toContain('base:')

    await input.trigger('keydown', { key: 'ArrowDown' })
    await input.trigger('keydown', { key: 'Enter' })
    await flushPromises()
    expect(wrapper.props('modelValue')).toBe('anime base:')
    // Only the values are offered while the last word is `key:`.
    const options = wrapper.findAll('[role="option"]').map((option) => option.text())
    expect(options).toEqual(['base:SDXL', 'base:"Flux.1 D"'])

    await input.trigger('keydown', { key: 'ArrowDown' })
    await input.trigger('keydown', { key: 'ArrowDown' })
    await input.trigger('keydown', { key: 'Enter' })
    await flushPromises()
    expect(wrapper.props('modelValue')).toBe('anime base:"Flux.1 D" ')
    expect(wrapper.emitted('commit')).toBeUndefined()
    wrapper.unmount()
  })
})
