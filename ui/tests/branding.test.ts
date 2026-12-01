/**
 * Branding: the MooBox LM mark (the outline box with ears from the redesign concept).
 *
 * The icon rail renders it through BrandMark (a monochrome currentColor
 * glyph in the text colour, no tile); the favicon is the same mark as a static tile SVG
 * in the default-light accent (near-black, monochrome).
 */
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter } from 'vue-router'
import BrandMark from '@/components/BrandMark.vue'
import AppRail from '@/components/AppRail.vue'
import { routes } from '@/router'

const UI = resolve(__dirname, '..')
const read = (path: string) => readFileSync(resolve(UI, path), 'utf8')

const BOX_PATH = 'M3 9 5.5 4 9 7h6l3.5-3L21 9v10a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1z'
const EYES_PATH = 'M9 13h.01M15 13h.01'
const EYE_PATHS = ['M9 13h.01', 'M15 13h.01']

describe('BrandMark', () => {
  it('renders the concept outline mark as a decorative currentColor glyph', () => {
    const wrapper = mount(BrandMark)
    const svg = wrapper.get('svg')
    expect(svg.attributes('viewBox')).toBe('0 0 24 24')
    expect(svg.attributes('fill')).toBe('none')
    expect(svg.attributes('stroke')).toBe('currentColor')
    expect(svg.attributes('aria-hidden')).toBe('true')
    expect(svg.attributes('focusable')).toBe('false')
    expect(svg.attributes('width')).toBe('28')
    expect(svg.attributes('height')).toBe('28')
    const paths = wrapper.findAll('path')
    expect(paths).toHaveLength(3)
    expect(paths[0]!.attributes('d')).toBe(BOX_PATH)
    // The favicon's EYES_PATH split into one dot per eye, drawn the same way and untransformed at rest.
    for (const [index, eye] of paths.slice(1).entries()) {
      expect(eye.attributes('d')).toBe(EYE_PATHS[index])
      expect(eye.attributes('stroke-linecap')).toBe('round')
      expect(eye.attributes('stroke-width')).toBe('2.4')
      expect(eye.attributes('style') ?? '').not.toContain('transform')
    }
  })

  it('takes its size from the size prop', () => {
    const svg = mount(BrandMark, { props: { size: 48 } }).get('svg')
    expect(svg.attributes('width')).toBe('48')
    expect(svg.attributes('height')).toBe('48')
  })

  it('pins the path strings in the component source and uses no raw colour', () => {
    const source = read('src/components/BrandMark.vue')
    expect(source).toContain(BOX_PATH)
    for (const eye of EYE_PATHS) expect(source).toContain(eye)
    expect(source).not.toMatch(/#[0-9a-f]{3,8}\b/i)
  })
})

describe('favicon', () => {
  it('is the concept mark in white on a near-black rounded square, 24 of 32 units wide', () => {
    const svg = read('public/favicon.svg').trim()
    expect(svg).toBe(
      '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">' +
        '<rect width="32" height="32" rx="6" fill="#111111"/>' +
        '<g transform="translate(16 16) scale(1.3333) translate(-12 -12)" fill="none" stroke="#ffffff" stroke-width="1.75" stroke-linejoin="round">' +
        `<path d="${BOX_PATH}"/>` +
        `<path d="${EYES_PATH}" stroke-linecap="round" stroke-width="2.4"/>` +
        '</g></svg>',
    )
  })

  it('matches the default-light accent and on-accent tokens', () => {
    const theme = read('src/themes/default-light.css')
    expect(theme).toMatch(/--lm-color-accent:\s*#111111;/i)
    expect(theme).toMatch(/--lm-color-on-accent:\s*#ffffff;/i)
  })

  it('stays linked from index.html with a relative href', () => {
    expect(read('index.html')).toContain('<link rel="icon" type="image/svg+xml" href="./favicon.svg" />')
  })
})

describe('rail brand mark', () => {
  afterEach(() => {
    vi.useRealTimers()
  })

  it('shows the mark in currentColor (no accent tile) as the labelled home link', async () => {
    vi.useFakeTimers()
    const router = createRouter({ history: createMemoryHistory(), routes })
    await router.push('/loras')
    const rail = mount(AppRail, { global: { plugins: [router] } })
    const home = rail.get('a[href="/loras"][aria-label="MooBox LM home"]')
    expect(home.classes()).toContain('text-fg')
    expect(home.find('.bg-accent').exists()).toBe(false)
    const svg = home.get('svg')
    expect(svg.attributes('viewBox')).toBe('0 0 24 24')
    expect(svg.attributes('width')).toBe('32')
    expect(svg.attributes('stroke')).toBe('currentColor')
    expect(svg.attributes('aria-hidden')).toBe('true')
    expect(home.get('path').attributes('d')).toBe(BOX_PATH)
    expect(home.findAll('svg')).toHaveLength(1)
    rail.unmount()
  })
})
