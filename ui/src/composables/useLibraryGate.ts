/**
 * State of an opt-in library (Other models, ...): `disabled` while its feature
 * setting is off, `noFolder` while it is on but no model folder exists,
 * otherwise `ready`. Libraries without a `feature` are always ready.
 */

import { ref } from 'vue'
import { createModelApi, settingsApi } from '@/api/endpoints'
import { systemApi } from '@/api/maintenance'
import { useAppSettings } from './useAppSettings'
import { isLibraryEnabled, type LibraryConfig } from '@/config/libraries'

export type LibraryGateState = 'loading' | 'ready' | 'disabled' | 'noFolder' | 'error'

export function useLibraryGate(config: LibraryConfig) {
  const { load, patch, error: settingsError } = useAppSettings()
  const state = ref<LibraryGateState>(config.feature ? 'loading' : 'ready')
  const error = ref('')

  async function hasFolders(): Promise<boolean> {
    if (config.rootsBySubType) {
      const bySubType = await systemApi.otherRootsBySubtype()
      return Object.values(bySubType).some((roots) => roots.length > 0)
    }
    return (await createModelApi(config.prefix).roots()).length > 0
  }

  async function check(): Promise<void> {
    if (!config.feature) return
    state.value = 'loading'
    try {
      const settings = await load(true)
      if (!settings) throw new Error(settingsError.value ?? '')
      if (!isLibraryEnabled(config, settings)) state.value = 'disabled'
      else state.value = (await hasFolders()) ? 'ready' : 'noFolder'
    } catch (err) {
      error.value = (err as Error).message
      state.value = 'error'
    }
  }

  /** Switches the feature on (the same POST as the Settings toggle), then checks again. */
  async function enable(): Promise<void> {
    if (!config.feature) return
    await settingsApi.update({ [config.feature]: true })
    patch({ [config.feature]: true })
    await check()
  }

  return { state, error, check, enable }
}
