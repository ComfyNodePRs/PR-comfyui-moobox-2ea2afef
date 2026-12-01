<script setup lang="ts">
/**
 * The MooBox LM mark from the redesign concept: a box with two ear points and
 * two eyes, drawn as a 1.75px outline on a 24x24 grid.
 *
 * Always a monochrome currentColor glyph and always decorative: the
 * surrounding element sets the colour, so every theme colours it through its
 * tokens. The favicon is the same mark on a near-black tile. Each eye is its
 * own dot here so it can follow the pointer and blink (useLogoEyes).
 */
import { computed, useTemplateRef } from 'vue'
import { BLINK_SCALE, useLogoEyes } from '@/composables/useLogoEyes'

withDefaults(defineProps<{ size?: number }>(), { size: 28 })

const BOX_PATH = 'M3 9 5.5 4 9 7h6l3.5-3L21 9v10a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1z'
const EYE_PATHS = ['M9 13h.01', 'M15 13h.01']

const mark = useTemplateRef<SVGSVGElement>('mark')
const { offset, blink } = useLogoEyes(mark)
const eyeTransform = computed(() => {
  const { x, y } = offset.value
  if (x === 0 && y === 0 && !blink.value) return undefined
  return `translate(${x}px, ${y}px) scaleY(${blink.value ? BLINK_SCALE : 1})`
})
</script>

<template>
  <svg
    ref="mark"
    class="inline-block flex-none align-middle"
    :width="size"
    :height="size"
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    stroke-width="1.75"
    stroke-linejoin="round"
    aria-hidden="true"
    focusable="false"
  >
    <path :d="BOX_PATH" />
    <path
      v-for="eye in EYE_PATHS"
      :key="eye"
      :d="eye"
      class="origin-center transition-transform [transform-box:fill-box]"
      :style="{ transform: eyeTransform }"
      stroke-linecap="round"
      stroke-width="2.4"
    />
  </svg>
</template>
