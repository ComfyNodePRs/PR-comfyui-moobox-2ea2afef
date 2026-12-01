<script setup lang="ts">
/**
 * Side panel of the browse pages (folder panel, quick view). Docked, it
 * renders its content in place and the content handles `open` itself
 * (`v-show` / `v-if`). As an overlay (narrow windows) the content opens in a
 * Sheet over the grid: scrim, focus trap, Escape and focus return come from
 * the primitive; any dismissal emits `close`.
 */
import { Sheet, SheetContent, SheetTitle } from '@/components/ui/sheet'

defineProps<{ overlay: boolean; open: boolean; side: 'left' | 'right'; label: string }>()
const emit = defineEmits<{ close: [] }>()
</script>

<template>
  <Sheet v-if="overlay" :open="open" @update:open="(value) => value || emit('close')">
    <SheetContent :side="side" class="w-auto max-w-[90vw] bg-surface" :aria-describedby="undefined">
      <SheetTitle class="sr-only">{{ label }}</SheetTitle>
      <slot />
    </SheetContent>
  </Sheet>
  <slot v-else />
</template>
