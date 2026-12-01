<script setup lang="ts">
/** Version, environment, credits and licence. */
import EnvironmentPanel from '@/components/EnvironmentPanel.vue'
import CreditsBlock from './CreditsBlock.vue'
import VersionFacts from './VersionFacts.vue'
import { t } from '@/i18n'
</script>

<template>
  <div class="flex flex-col gap-5">
    <VersionFacts />
    <section class="flex flex-col gap-2" aria-labelledby="about-environment-title">
      <h3 id="about-environment-title" class="lm-overline">{{ t('about.environment') }}</h3>
      <EnvironmentPanel />
    </section>
    <CreditsBlock />
  </div>
</template>
