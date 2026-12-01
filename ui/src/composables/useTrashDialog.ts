/**
 * Open state of the "Recently deleted" dialog. The rail mounts the dialog
 * (TrashDialog.vue, loaded on first open); the library Tools menu, the
 * command palette and the Settings card open it through this shared ref.
 */

import { ref } from 'vue'

const open = ref(false)

export function useTrashDialog() {
  return { open }
}
