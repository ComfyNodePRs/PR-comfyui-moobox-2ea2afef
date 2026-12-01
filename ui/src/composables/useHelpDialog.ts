/** Opens the Help dialog (mounted by the rail) from elsewhere, optionally on one tab. */

import { ref } from 'vue'

export type HelpTab = 'shortcuts' | 'tour' | 'docs'

const requested = ref<HelpTab | null>(null)

export function useHelpDialog() {
  return {
    requested,
    open: (tab: HelpTab = 'shortcuts') => (requested.value = tab),
    close: () => (requested.value = null),
  }
}
