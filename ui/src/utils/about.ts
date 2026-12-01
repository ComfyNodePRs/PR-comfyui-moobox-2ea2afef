/** Facts of Settings > About that are worked out in the UI. */

import { t } from '@/i18n'

/** When the UI bundle was built and from which commit; "development" when the source runs unbuilt. */
export const uiBuildStamp = (): string => (typeof __LM_UI_BUILD__ === 'string' && __LM_UI_BUILD__ ? __LM_UI_BUILD__ : t('about.uiBuildDev'))

/** How the plugin folder was installed, in words: a git checkout is updated with `git pull`, an archive is replaced. */
export const installTypeText = (hasGit: boolean): string => t(hasGit ? 'about.install.git' : 'about.install.archive')
