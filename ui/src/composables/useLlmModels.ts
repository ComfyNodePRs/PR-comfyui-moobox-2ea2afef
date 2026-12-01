/**
 * "Load models" of the AI settings card. Ollama and custom servers are asked at the typed address
 * (`GET llm/models`, the saved key never travels to a typed address); every other provider is asked by the
 * backend with the saved provider and key (`GET llm/provider-models`), so that button waits until the AI fields
 * are saved. A provider that refuses answers an empty list plus `error`, shown under the model field.
 */

import { computed, ref, shallowRef, type Ref } from 'vue'
import { systemApi } from '@/api/maintenance'
import type { Draft } from '@/utils/settingsModel'
import { t } from '@/i18n'

/** Fields whose unsaved edit makes a backend listing ask the wrong provider or key. */
export const LLM_CONNECTION_KEYS = ['llm_provider', 'llm_api_base', 'llm_api_key']
const TYPED_ADDRESS = new Set(['ollama', 'custom'])

export function useLlmModels(draft: Readonly<Ref<Draft | null>>, changed: Readonly<Ref<string[]>>) {
  const models = shallowRef<Record<string, string[]>>({})
  const errors = shallowRef<Record<string, string>>({})
  const loading = ref(false)

  const provider = computed(() => String(draft.value?.llm_provider ?? ''))
  /** Why "Load models" cannot run now, or '' when it can. */
  const blockedReason = computed(() =>
    !TYPED_ADDRESS.has(provider.value) && changed.value.some((key) => LLM_CONNECTION_KEYS.includes(key)) ? t('set.loadModels.unsaved') : '',
  )
  const list = computed(() => models.value[provider.value] ?? [])
  const error = computed(() => errors.value[provider.value] ?? '')

  async function load(): Promise<void> {
    if (blockedReason.value || loading.value) return
    const current = provider.value
    loading.value = true
    try {
      if (TYPED_ADDRESS.has(current)) {
        const found = await systemApi.serverModels(current as 'ollama' | 'custom', String(draft.value?.llm_api_base ?? ''))
        models.value = { ...models.value, [current]: found }
        errors.value = { ...errors.value, [current]: '' }
      } else {
        const answer = await systemApi.providerModels()
        models.value = { ...models.value, ...answer.models }
        errors.value = { ...errors.value, ...Object.fromEntries(Object.keys(answer.models).map((key) => [key, answer.error ?? ''])) }
      }
    } catch (err) {
      errors.value = { ...errors.value, [current]: (err as Error).message }
    } finally {
      loading.value = false
    }
  }

  return { list, error, loading, blockedReason, load }
}
