/**
 * Living logo eyes: the pure offset maths, the one shared pointermove
 * listener, resting when the pointer is far, and prefers-reduced-motion.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import BrandMark from '@/components/BrandMark.vue'
import { EYE_MAX_SHIFT, EYE_RADIUS_PX, eyeOffset, jumpTarget } from '@/composables/useLogoEyes'

describe('eyeOffset', () => {
  it('rests outside the radius and on the centre', () => {
    expect(eyeOffset(EYE_RADIUS_PX + 1, 0, 0, 0)).toEqual({ x: 0, y: 0 })
    expect(eyeOffset(500, 500, 0, 0)).toEqual({ x: 0, y: 0 })
    expect(eyeOffset(10, 10, 10, 10)).toEqual({ x: 0, y: 0 })
  })

  it('points toward the pointer', () => {
    const right = eyeOffset(150, 100, 100, 100)
    expect(right.x).toBeGreaterThan(0)
    expect(right.y).toBeCloseTo(0)
    const upLeft = eyeOffset(40, 40, 100, 100)
    expect(upLeft.x).toBeLessThan(0)
    expect(upLeft.x).toBeCloseTo(upLeft.y)
  })

  it('never shifts further than the maximum and shifts a little more for a nearer pointer', () => {
    for (let distance = 1; distance <= EYE_RADIUS_PX; distance += 7) {
      const { x, y } = eyeOffset(distance, distance, 0, 0)
      expect(Math.hypot(x, y)).toBeLessThanOrEqual(EYE_MAX_SHIFT + 1e-9)
    }
    expect(eyeOffset(60, 0, 0, 0).x).toBeGreaterThan(eyeOffset(180, 0, 0, 0).x)
    expect(eyeOffset(180, 0, 0, 0).x).toBeGreaterThan(0)
  })
})

describe('jumpTarget', () => {
  it('stays within the bounded range and never repeats the previous target', () => {
    let seed = 7
    const random = () => ((seed = (seed * 16807) % 2147483647) - 1) / 2147483646
    let previous = { x: 0, y: 0 }
    let centres = 0
    for (let i = 0; i < 500; i++) {
      const next = jumpTarget(previous, random)
      expect(Math.hypot(next.x, next.y)).toBeLessThanOrEqual(EYE_MAX_SHIFT + 1e-9)
      expect(next).not.toEqual(previous)
      if (next.x === 0 && next.y === 0) centres++
      previous = next
    }
    expect(centres).toBeGreaterThan(0)
  })

  it('flips a random target that would land on the previous one', () => {
    const previous = jumpTarget({ x: 0, y: 0 }, () => 0.5)
    const next = jumpTarget(previous, () => 0.5)
    expect(next).not.toEqual(previous)
    expect(Math.hypot(next.x, next.y)).toBeCloseTo(Math.hypot(previous.x, previous.y))
  })

  it('goes back to the centre from an off-centre target, never from the centre', () => {
    expect(jumpTarget({ x: 1, y: 0 }, () => 0)).toEqual({ x: 0, y: 0 })
    expect(jumpTarget({ x: 0, y: 0 }, () => 0)).not.toEqual({ x: 0, y: 0 })
  })
})

function mockReducedMotion(reduced: boolean): void {
  window.matchMedia = ((query: string) => ({
    matches: reduced && query.includes('prefers-reduced-motion'),
    media: query,
    onchange: null,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
    addListener: () => undefined,
    removeListener: () => undefined,
    dispatchEvent: () => false,
  })) as typeof window.matchMedia
}

function pointerCalls(spy: { mock: { calls: unknown[][] } }): number {
  return spy.mock.calls.filter(([type]) => type === 'pointermove').length
}

describe('useLogoEyes in BrandMark', () => {
  const originalMatchMedia = window.matchMedia

  beforeEach(() => {
    vi.useFakeTimers()
  })

  afterEach(() => {
    vi.useRealTimers()
    vi.restoreAllMocks()
    window.matchMedia = originalMatchMedia
  })

  // The mark sits at 0,0 with a 26px box, so its centre is 13,13.
  function placeMark(): void {
    vi.spyOn(SVGElement.prototype, 'getBoundingClientRect').mockReturnValue(new DOMRect(0, 0, 26, 26))
  }

  function movePointer(x: number, y: number): void {
    window.dispatchEvent(new PointerEvent('pointermove', { clientX: x, clientY: y }))
    vi.advanceTimersByTime(20)
  }

  const eyeStyles = (wrapper: ReturnType<typeof mount>) => wrapper.findAll('path').slice(1).map((eye) => eye.attributes('style') ?? '')

  it('shares one passive pointermove listener between logos and removes it with the last one', () => {
    mockReducedMotion(false)
    const add = vi.spyOn(window, 'addEventListener')
    const remove = vi.spyOn(window, 'removeEventListener')
    const first = mount(BrandMark)
    const second = mount(BrandMark)
    expect(pointerCalls(add)).toBe(1)
    expect(add.mock.calls.find(([type]) => type === 'pointermove')![2]).toEqual({ passive: true })
    first.unmount()
    expect(pointerCalls(remove)).toBe(0)
    second.unmount()
    expect(pointerCalls(remove)).toBe(1)
  })

  it('follows a near pointer and glides back to rest when it moves far away', async () => {
    mockReducedMotion(false)
    placeMark()
    const wrapper = mount(BrandMark, { props: { size: 26 } })
    movePointer(113, 13)
    await wrapper.vm.$nextTick()
    for (const style of eyeStyles(wrapper)) expect(style).toMatch(/translate\(0\.\d+px, 0px\)/)
    movePointer(900, 13)
    await wrapper.vm.$nextTick()
    for (const style of eyeStyles(wrapper)) expect(style).not.toContain('transform')
    wrapper.unmount()
  })

  it('reads no layout while the pointer stays far and the eyes rest', () => {
    mockReducedMotion(false)
    placeMark()
    const wrapper = mount(BrandMark)
    movePointer(900, 900)
    const reads = vi.mocked(SVGElement.prototype.getBoundingClientRect).mock.calls.length
    movePointer(950, 900)
    movePointer(1000, 900)
    expect(vi.mocked(SVGElement.prototype.getBoundingClientRect).mock.calls.length).toBe(reads)
    wrapper.unmount()
  })

  it('jumps about while the pointer is far, never while it is near, and resumes after it leaves', async () => {
    mockReducedMotion(false)
    placeMark()
    let seed = 11
    vi.spyOn(Math, 'random').mockImplementation(() => ((seed = (seed * 16807) % 2147483647) - 1) / 2147483646)
    const wrapper = mount(BrandMark)
    const seen = new Set<string>()
    for (let i = 0; i < 12; i++) {
      vi.advanceTimersByTime(1000)
      await wrapper.vm.$nextTick()
      seen.add(eyeStyles(wrapper)[0]!)
    }
    expect(seen.size).toBeGreaterThan(2)
    for (const style of seen) {
      const match = style.match(/translate\((-?[\d.e-]+)px, (-?[\d.e-]+)px\)/)
      if (match) expect(Math.hypot(Number(match[1]), Number(match[2]))).toBeLessThanOrEqual(EYE_MAX_SHIFT + 1e-9)
    }

    movePointer(113, 13)
    await wrapper.vm.$nextTick()
    const following = eyeStyles(wrapper)[0]
    expect(following).toContain('translate(0.96px, 0px)')
    vi.advanceTimersByTime(20000)
    await wrapper.vm.$nextTick()
    expect(eyeStyles(wrapper)[0]!.replace(/ scaleY\([\d.]+\)/, '')).toBe(following!.replace(/ scaleY\([\d.]+\)/, ''))

    movePointer(900, 13)
    await wrapper.vm.$nextTick()
    expect(eyeStyles(wrapper)[0]).not.toMatch(/translate\((?!0px, 0px)/)
    vi.advanceTimersByTime(1000)
    await wrapper.vm.$nextTick()
    expect(eyeStyles(wrapper)[0]).toMatch(/translate\((?!0px, 0px)/)
    wrapper.unmount()
  })

  async function styleAt(wrapper: ReturnType<typeof mount>, ms: number): Promise<string> {
    vi.advanceTimersByTime(ms)
    await wrapper.vm.$nextTick()
    return eyeStyles(wrapper)[0]!
  }

  it('blinks while following a near pointer without losing the offset, and blinks twice now and then', async () => {
    mockReducedMotion(false)
    placeMark()
    vi.spyOn(Math, 'random').mockReturnValue(0) // first blink after 2.5 s, and a double one
    const wrapper = mount(BrandMark)
    movePointer(113, 13) // 20 ms
    expect(await styleAt(wrapper, 2480 + 10)).toBe('transform: translate(0.96px, 0px) scaleY(0.1);')
    expect(await styleAt(wrapper, 80)).toBe('transform: translate(0.96px, 0px) scaleY(1);')
    expect(await styleAt(wrapper, 70)).toBe('transform: translate(0.96px, 0px) scaleY(0.1);')
    expect(await styleAt(wrapper, 80)).toBe('transform: translate(0.96px, 0px) scaleY(1);')
    expect(await styleAt(wrapper, 2000)).toBe('transform: translate(0.96px, 0px) scaleY(1);')
    wrapper.unmount()
  })

  it('blinks once while the pointer is far', async () => {
    mockReducedMotion(false)
    placeMark()
    vi.spyOn(Math, 'random').mockReturnValue(0.99) // no double blink; first blink after 5965 ms
    const wrapper = mount(BrandMark)
    expect(await styleAt(wrapper, 5970)).toContain('scaleY(0.1)')
    expect(await styleAt(wrapper, 80)).not.toContain('scaleY(0.1)')
    expect(await styleAt(wrapper, 100)).not.toContain('scaleY(0.1)')
    wrapper.unmount()
  })

  it('stays static under prefers-reduced-motion: no listener, no idle timers', async () => {
    mockReducedMotion(true)
    placeMark()
    const add = vi.spyOn(window, 'addEventListener')
    const wrapper = mount(BrandMark)
    expect(pointerCalls(add)).toBe(0)
    expect(vi.getTimerCount()).toBe(0)
    movePointer(40, 13)
    vi.advanceTimersByTime(30000)
    await wrapper.vm.$nextTick()
    for (const style of eyeStyles(wrapper)) expect(style).not.toContain('transform')
    wrapper.unmount()
  })

  it('cancels its idle timers on unmount', () => {
    mockReducedMotion(false)
    const wrapper = mount(BrandMark)
    expect(vi.getTimerCount()).toBeGreaterThan(0)
    wrapper.unmount()
    expect(vi.getTimerCount()).toBe(0)
  })
})
