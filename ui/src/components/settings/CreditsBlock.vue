<script setup lang="ts">
/** Credits and licence notice (Settings > About). The facts are in config/credits.ts, the wording in i18n/aboutMessages.ts. */
import { CREDITS } from '@/config/credits'
import { t } from '@/i18n'
</script>

<template>
  <section class="flex flex-col gap-1 text-sm" aria-labelledby="about-credits-title" data-testid="about-credits">
    <h3 id="about-credits-title" class="lm-overline">{{ t('about.credits.title') }}</h3>
    <p>{{ t('about.credits.inspired', { project: CREDITS.inspiredBy, author: CREDITS.inspiredByAuthor }) }}</p>
    <p>{{ t('about.credits.license', { license: CREDITS.licenseId }) }}</p>
  </section>
</template>
