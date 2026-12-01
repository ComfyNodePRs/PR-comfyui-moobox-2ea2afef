/**
 * App-wide, promise-based directory picker, like the confirm dialog:
 * `pickDirectory(initial)` resolves with the chosen absolute path, or `null`
 * for Cancel. `DirectoryPickerDialog` (mounted once in App.vue) renders it.
 */

import { shallowRef } from 'vue'

interface PickerRequest {
  initial: string
  resolve: (path: string | null) => void
}

const pickerState = shallowRef<PickerRequest | null>(null)

export function useDirectoryPicker() {
  function pickDirectory(initial = ''): Promise<string | null> {
    pickerState.value?.resolve(null)
    return new Promise((resolve) => {
      pickerState.value = {
        initial,
        resolve: (path) => {
          pickerState.value = null
          resolve(path)
        },
      }
    })
  }
  return { pickerState, pickDirectory }
}
