<script setup lang="ts">
/** Route component of every library: the generic page behind the gate of opt-in libraries. */
import LibraryGate from '@/components/LibraryGate.vue'
import LibraryPage from './LibraryPage.vue'
import type { LibraryPrefix } from '@/api/types'

defineProps<{ prefix: LibraryPrefix }>()
</script>

<template>
  <LibraryGate :prefix="prefix"><LibraryPage :prefix="prefix" /></LibraryGate>
</template>
