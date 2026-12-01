/**
 * Search tokens in the local library search (pure, no Vue):
 *
 *   anime base:SDXL tag:"film grain" -tag:nsfw type:locon folder:styles fav:yes update:yes
 *
 * A token is one whitespace-separated word `key:value` (key case-insensitive,
 * value quoted with "..." when it holds spaces; no quotes inside values).
 * `-` negates, which only `tag` supports (the list endpoint's `tag_exclude`).
 * `fav` and `update` take yes / true / 1 / on. `used:` (usage count) and
 * `size:` (file size) take a range (`parseRange`): `used:0`, `used:>5`,
 * `used:2..10`, `size:>200` (MB without a unit), `size:<1.5gb`,
 * `size:100mb..2gb`. `no:` takes preview / hash / metadata / triggers.
 * Everything else (unknown keys, empty values, other negations, invalid flag,
 * range or `no:` values) stays free text, which is what the box sends as
 * `search`.
 */

import type { HealthFlag } from '@/api/types'

export const TOKEN_KEYS = ['base', 'tag', 'type', 'folder', 'fav', 'update', 'used', 'size', 'no'] as const
export type TokenKey = (typeof TOKEN_KEYS)[number]

/** Keys whose value is a yes flag. */
export const FLAG_KEYS: readonly TokenKey[] = ['fav', 'update']
const FLAG_ON = new Set(['yes', 'true', '1', 'on'])

/** `no:` values and the health flag each one sends. */
export const NO_VALUES: ReadonlyMap<string, HealthFlag> = new Map([
  ['preview', 'no_preview'],
  ['hash', 'no_hash'],
  ['metadata', 'no_metadata'],
  ['triggers', 'no_trigger_words'],
])

/** Inclusive bounds; null = open. */
export interface Range {
  min: number | null
  max: number | null
}

const SIZE_UNITS: Record<string, number> = { kb: 1024, mb: 1024 ** 2, gb: 1024 ** 3 }

/** One bound: a count (a whole number) or a size (a number with kb / mb / gb, MB without a unit) in bytes. */
function parseAmount(text: string, unit: 'count' | 'bytes'): number | null {
  if (unit === 'count') return /^\d+$/.test(text) ? Number(text) : null
  const match = /^(\d+(?:\.\d+)?|\.\d+)(kb|mb|gb)?$/i.exec(text)
  return match ? Math.round(Number(match[1]) * SIZE_UNITS[(match[2] ?? 'mb').toLowerCase()]) : null
}

/**
 * The inclusive range of a `used:` / `size:` value, or null when it is not
 * one: `N` (exactly; counts only, a size is never exact), `>N`, `>=N`, `<N`,
 * `<=N`, `A..B` (A <= B).
 */
export function parseRange(value: string, unit: 'count' | 'bytes'): Range | null {
  const bounds = value.split('..')
  if (bounds.length > 2) return null
  if (bounds.length === 2) {
    const min = parseAmount(bounds[0], unit)
    const max = parseAmount(bounds[1], unit)
    return min !== null && max !== null && min <= max ? { min, max } : null
  }
  const match = /^(>=|<=|>|<)?(.+)$/.exec(value)
  if (!match) return null
  const amount = parseAmount(match[2], unit)
  if (amount === null) return null
  switch (match[1]) {
    case '>':
      return { min: amount + 1, max: null }
    case '>=':
      return { min: amount, max: null }
    case '<':
      return amount > 0 ? { min: null, max: amount - 1 } : null
    case '<=':
      return { min: null, max: amount }
    default:
      return unit === 'count' ? { min: amount, max: amount } : null
  }
}

const rangeOf = (key: TokenKey, value: string) => parseRange(value, key === 'used' ? 'count' : 'bytes')

export interface SearchToken {
  key: TokenKey
  value: string
  negated: boolean
  /** Character range in the input (for removal). */
  start: number
  end: number
}

export interface ParsedSearch {
  tokens: SearchToken[]
  /** The input without its tokens, whitespace collapsed. */
  text: string
}

const isKey = (value: string): value is TokenKey => (TOKEN_KEYS as readonly string[]).includes(value)

interface Word {
  start: number
  end: number
  /** Unquoted value of a `key:"..."` word. */
  key?: string
  negated?: boolean
  value?: string
}

/** Splits on whitespace; `key:"a b"` is one word (an unclosed quote runs to the end). */
function words(input: string): Word[] {
  const out: Word[] = []
  let i = 0
  while (i < input.length) {
    if (/\s/.test(input[i])) {
      i++
      continue
    }
    const start = i
    const head = /^(-?)([a-zA-Z]+):/.exec(input.slice(i))
    if (head) {
      const valueStart = i + head[0].length
      if (input[valueStart] === '"') {
        const close = input.indexOf('"', valueStart + 1)
        const end = close < 0 ? input.length : close + 1
        out.push({ start, end, key: head[2].toLowerCase(), negated: head[1] === '-', value: input.slice(valueStart + 1, close < 0 ? input.length : close) })
        i = end
        continue
      }
      while (i < input.length && !/\s/.test(input[i])) i++
      out.push({ start, end: i, key: head[2].toLowerCase(), negated: head[1] === '-', value: input.slice(valueStart, i) })
      continue
    }
    while (i < input.length && !/\s/.test(input[i])) i++
    out.push({ start, end: i })
  }
  return out
}

function toToken(word: Word): SearchToken | null {
  if (word.key === undefined || !isKey(word.key)) return null
  const value = (word.value ?? '').trim()
  if (!value) return null
  if (word.negated && word.key !== 'tag') return null
  if (FLAG_KEYS.includes(word.key) && !FLAG_ON.has(value.toLowerCase())) return null
  if ((word.key === 'used' || word.key === 'size') && !rangeOf(word.key, value)) return null
  if (word.key === 'no' && !NO_VALUES.has(value.toLowerCase())) return null
  return { key: word.key, value, negated: !!word.negated, start: word.start, end: word.end }
}

export function parseSearchTokens(input: string): ParsedSearch {
  const tokens: SearchToken[] = []
  const text: string[] = []
  for (const word of words(input)) {
    const token = toToken(word)
    if (token) tokens.push(token)
    else text.push(input.slice(word.start, word.end))
  }
  return { tokens, text: text.join(' ') }
}

/** The input without one token (its range), whitespace collapsed. */
export function removeSearchToken(input: string, token: Pick<SearchToken, 'start' | 'end'>): string {
  return `${input.slice(0, token.start)} ${input.slice(token.end)}`.replace(/\s+/g, ' ').trim()
}

/** `key:value`, quoted when the value holds whitespace. */
export function formatToken(key: TokenKey, value: string, negated = false): string {
  const shown = /\s/.test(value) ? `"${value.replace(/"/g, '')}"` : value
  return `${negated ? '-' : ''}${key}:${shown}`
}

/** Known values per key, used to turn `base:sdxl` into the stored spelling `SDXL`. */
export type TokenValues = Partial<Record<TokenKey, readonly string[]>>

export interface TokenFilters {
  baseModels: string[]
  tags: string[]
  excludeTags: string[]
  modelTypes: string[]
  /** Last `folder:` token ('' = none). */
  folder: string
  favoritesOnly: boolean
  updatesOnly: boolean
  /** Last `used:` token (usage count, inclusive; null = open). */
  usedMin: number | null
  usedMax: number | null
  /** Last `size:` token (bytes, inclusive; null = open). */
  sizeMin: number | null
  sizeMax: number | null
  /** `no:` tokens. */
  health: HealthFlag[]
}

function canonical(value: string, known: readonly string[] | undefined): string {
  const lower = value.toLowerCase()
  return known?.find((entry) => entry.toLowerCase() === lower) ?? value
}

const pushUnique = <T extends string>(list: T[], value: T) => {
  if (!list.includes(value)) list.push(value)
}

/** The list-query parts of the tokens; tags are lower-cased (the backend compares them that way). */
export function tokenFilters(tokens: readonly SearchToken[], known: TokenValues = {}): TokenFilters {
  const out: TokenFilters = {
    baseModels: [],
    tags: [],
    excludeTags: [],
    modelTypes: [],
    folder: '',
    favoritesOnly: false,
    updatesOnly: false,
    usedMin: null,
    usedMax: null,
    sizeMin: null,
    sizeMax: null,
    health: [],
  }
  for (const token of tokens) {
    if (token.key === 'base') pushUnique(out.baseModels, canonical(token.value, known.base))
    else if (token.key === 'tag') pushUnique(token.negated ? out.excludeTags : out.tags, token.value.toLowerCase())
    else if (token.key === 'type') pushUnique(out.modelTypes, canonical(token.value, known.type))
    else if (token.key === 'folder') out.folder = canonical(token.value.replace(/^\/+|\/+$/g, ''), known.folder)
    else if (token.key === 'fav') out.favoritesOnly = true
    else if (token.key === 'update') out.updatesOnly = true
    else if (token.key === 'no') pushUnique(out.health, NO_VALUES.get(token.value.toLowerCase()) as HealthFlag)
    else {
      const range = rangeOf(token.key, token.value) as Range
      if (token.key === 'used') [out.usedMin, out.usedMax] = [range.min, range.max]
      else [out.sizeMin, out.sizeMax] = [range.min, range.max]
    }
  }
  return out
}

export interface TokenCompletion {
  /** What the option shows, e.g. `base:` or `base:SDXL`. */
  label: string
  /** The whole input after picking it. */
  text: string
}

const FLAG_COMPLETION = ['yes']
/** Fixed completions; one ending in an operator (`used:>`) waits for its number. */
const FIXED_COMPLETIONS: Partial<Record<TokenKey, readonly string[]>> = {
  used: ['0', '>'],
  size: ['>'],
  no: [...NO_VALUES.keys()],
}

/**
 * Completions for the word at the end of the input: a key prefix (`ba` →
 * `base:`) or a `key:partial` value (known values starting with, then
 * containing, the partial text; at most `limit`). A completed value ends with a
 * space so the next word can start; a completed key or operator does not.
 */
export function tokenCompletions(input: string, values: TokenValues, limit = 8): TokenCompletion[] {
  const match = /(^|\s)(-?)([a-zA-Z]*)(?::("?)([^\s"]*))?$/.exec(input)
  if (!match) return []
  const [, , minus, rawKey, , partial] = match
  const typedColon = input.slice(match.index + match[1].length).includes(':')
  const before = input.slice(0, match.index + match[1].length)
  const key = rawKey.toLowerCase()
  if (!typedColon) {
    if (!key) return []
    return TOKEN_KEYS.filter((entry) => entry.startsWith(key) && (!minus || entry === 'tag')).map((entry) => {
      const label = `${minus}${entry}:`
      return { label, text: `${before}${label}` }
    })
  }
  if (!isKey(key) || (minus && key !== 'tag')) return []
  const known = FLAG_KEYS.includes(key) ? FLAG_COMPLETION : (FIXED_COMPLETIONS[key] ?? values[key] ?? [])
  const query = (partial ?? '').toLowerCase()
  const starts = known.filter((value) => value.toLowerCase().startsWith(query))
  const contains = query ? known.filter((value) => !value.toLowerCase().startsWith(query) && value.toLowerCase().includes(query)) : []
  return [...starts, ...contains]
    .slice(0, limit)
    .map((value) => {
      const label = formatToken(key, value, !!minus)
      return { label, text: `${before}${label}${value.endsWith('>') ? '' : ' '}` }
    })
}
