/**
 * Living eyes for the brand mark: they follow the pointer while it is within
 * EYE_RADIUS_PX of the logo and jump about when it is not. They blink every
 * few seconds either way, now and then twice.
 *
 * All mounted logos share one passive window `pointermove` listener, throttled
 * to one update per animation frame and attached only while a logo is
 * mounted. A logo whose eyes rest with the pointer far away skips the frame
 * on its last known centre without reading layout. Off under
 * prefers-reduced-motion. Offsets are in units of the mark's 24x24 grid.
 */

import { onBeforeUnmount, onMounted, shallowRef, watch, type Ref } from 'vue'
import { useMediaQuery } from '@vueuse/core'

export interface EyeOffset {
  x: number
  y: number
}

/** Pointer distance (CSS px from the logo centre) within which the eyes follow. */
export const EYE_RADIUS_PX = 200
/** Largest shift in grid units; keeps the dots well inside the box outline. */
export const EYE_MAX_SHIFT = 1.2
/** Inside this distance the shift fades to zero, so a pointer on the logo does not make the eyes jitter. */
const EYE_DEAD_ZONE_PX = 24
const REST: EyeOffset = { x: 0, y: 0 }
/** Idle jumps: a new target every JUMP_MIN_MS to JUMP_MIN_MS + JUMP_SPREAD_MS. */
const JUMP_MIN_MS = 1500
const JUMP_SPREAD_MS = 3500
/** Pause before jumping again once the pointer leaves the radius. */
const JUMP_RESUME_MS = 1000
/** A jump goes between this share of EYE_MAX_SHIFT and the full shift, or back to the centre. */
const JUMP_MIN_SHIFT = 0.4
const JUMP_CENTRE_CHANCE = 0.25
/** Blinks: one every BLINK_MIN_MS to BLINK_MIN_MS + BLINK_SPREAD_MS, sometimes a double one. */
const BLINK_MIN_MS = 2500
const BLINK_SPREAD_MS = 3500
const BLINK_CLOSED_MS = 80
const DOUBLE_BLINK_CHANCE = 1 / 6
/** Start of the second blink of a double blink, after the start of the first. */
const DOUBLE_BLINK_GAP_MS = 150
/** Vertical scale of a closed eye. */
export const BLINK_SCALE = 0.1

/**
 * The eye shift toward the pointer: zero outside the radius, at most
 * EYE_MAX_SHIFT, a little larger for a nearer pointer.
 */
export function eyeOffset(pointerX: number, pointerY: number, centreX: number, centreY: number): EyeOffset {
  const dx = pointerX - centreX
  const dy = pointerY - centreY
  const distance = Math.hypot(dx, dy)
  if (distance === 0 || distance > EYE_RADIUS_PX) return REST
  const shift = EYE_MAX_SHIFT * Math.min(1, distance / EYE_DEAD_ZONE_PX) * (1 - 0.4 * (distance / EYE_RADIUS_PX))
  return { x: (dx / distance) * shift, y: (dy / distance) * shift }
}

/**
 * The next idle jump: back to the centre now and then, otherwise a random
 * direction at JUMP_MIN_SHIFT to 1 times EYE_MAX_SHIFT. Never the previous target.
 */
export function jumpTarget(previous: EyeOffset, random: () => number = Math.random): EyeOffset {
  const atCentre = previous.x === 0 && previous.y === 0
  if (!atCentre && random() < JUMP_CENTRE_CHANCE) return REST
  const angle = random() * 2 * Math.PI
  const shift = EYE_MAX_SHIFT * (JUMP_MIN_SHIFT + (1 - JUMP_MIN_SHIFT) * random())
  const target = { x: Math.cos(angle) * shift, y: Math.sin(angle) * shift }
  return target.x === previous.x && target.y === previous.y ? { x: -target.x, y: -target.y } : target
}

type Track = (x: number, y: number) => void

const trackers = new Set<Track>()
let pointerX = 0
let pointerY = 0
let frame = 0

function onFrame(): void {
  frame = 0
  for (const track of trackers) track(pointerX, pointerY)
}

function onPointerMove(event: PointerEvent): void {
  pointerX = event.clientX
  pointerY = event.clientY
  if (!frame) frame = requestAnimationFrame(onFrame)
}

function subscribe(track: Track): void {
  if (trackers.size === 0) window.addEventListener('pointermove', onPointerMove, { passive: true })
  trackers.add(track)
}

function unsubscribe(track: Track): void {
  if (!trackers.delete(track) || trackers.size > 0) return
  window.removeEventListener('pointermove', onPointerMove)
  cancelAnimationFrame(frame)
  frame = 0
}

export function useLogoEyes(target: Readonly<Ref<Element | null>>) {
  const offset = shallowRef<EyeOffset>(REST)
  const blink = shallowRef(false)
  const reducedMotion = useMediaQuery('(prefers-reduced-motion: reduce)')
  let near = false
  let centre: EyeOffset | null = null
  let jumpTimer = 0
  let blinkTimer = 0

  const track: Track = (x, y) => {
    if (!near && centre && Math.hypot(x - centre.x, y - centre.y) > EYE_RADIUS_PX * 1.5) return
    const el = target.value
    if (!el) return
    const rect = el.getBoundingClientRect()
    centre = { x: rect.left + rect.width / 2, y: rect.top + rect.height / 2 }
    if (Math.hypot(x - centre.x, y - centre.y) > EYE_RADIUS_PX) {
      if (near) {
        near = false
        offset.value = REST
        scheduleJump(JUMP_RESUME_MS)
      }
      return
    }
    if (!near) clearTimeout(jumpTimer)
    near = true
    offset.value = eyeOffset(x, y, centre.x, centre.y)
  }

  function scheduleJump(delay: number): void {
    clearTimeout(jumpTimer)
    jumpTimer = window.setTimeout(() => {
      offset.value = jumpTarget(offset.value)
      scheduleJump(JUMP_MIN_MS + Math.random() * JUMP_SPREAD_MS)
    }, delay)
  }

  // One blink at a time: the next one is only scheduled once the current one is over.
  function blinkOnce(then: () => void): void {
    blink.value = true
    blinkTimer = window.setTimeout(() => {
      blink.value = false
      then()
    }, BLINK_CLOSED_MS)
  }

  function scheduleBlink(): void {
    blinkTimer = window.setTimeout(() => {
      const double = Math.random() < DOUBLE_BLINK_CHANCE
      blinkOnce(() => {
        if (double) blinkTimer = window.setTimeout(() => blinkOnce(scheduleBlink), DOUBLE_BLINK_GAP_MS - BLINK_CLOSED_MS)
        else scheduleBlink()
      })
    }, BLINK_MIN_MS + Math.random() * BLINK_SPREAD_MS)
  }

  function stop(): void {
    unsubscribe(track)
    clearTimeout(jumpTimer)
    clearTimeout(blinkTimer)
    near = false
    centre = null
    offset.value = REST
    blink.value = false
  }

  function start(): void {
    stop()
    if (reducedMotion.value) return
    subscribe(track)
    scheduleJump(JUMP_MIN_MS + Math.random() * JUMP_SPREAD_MS)
    scheduleBlink()
  }

  onMounted(start)
  watch(reducedMotion, start)
  onBeforeUnmount(stop)

  return { offset, blink }
}
