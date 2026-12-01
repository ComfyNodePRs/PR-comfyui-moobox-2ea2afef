<script setup lang="ts">
import type { HTMLAttributes } from 'vue'
import { cn } from '@/lib/utils'

const props = defineProps<{ class?: HTMLAttributes['class'] }>()
</script>

<template>
  <kbd data-slot="command-shortcut" :class="cn('lm-kbd ml-auto flex-none', props.class)" aria-hidden="true">
    <slot />
  </kbd>
</template>
