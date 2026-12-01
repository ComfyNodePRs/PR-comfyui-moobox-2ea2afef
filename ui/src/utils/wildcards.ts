/** Wildcard library helpers. */

import type { ModelItem } from '@/api/types'
import { t } from '@/i18n'

/** The first message of a pack the scan could not fully read (parse errors first, then unsupported files); '' when it is fine. */
export function wildcardWarning(item: ModelItem): string {
  if (item.errors?.length) return item.errors[0]
  if (item.unsupported_files?.length) return t('wildcards.warning.unsupported', { count: item.unsupported_files.length })
  return ''
}

/** The key as the backend normalizes it (`normalize_wildcard_key`): forward slashes, no outer slashes, lower case. */
const normalizeKey = (value: string) => value.replace(/\\/g, '/').replace(/^\/+|\/+$/g, '').toLowerCase()

/** The runtime key of a source key under a key prefix and alias (`_effective_key`); an empty alias keeps the source key. */
export function effectiveWildcardKey(key: string, namespace: string, alias = ''): string {
  const name = alias.trim() || key
  const prefix = normalizeKey(namespace.trim())
  return normalizeKey(prefix ? `${prefix}/${normalizeKey(name)}` : name)
}

/** What a prompt writes to use a key. */
export const wildcardReference = (key: string) => `__${key}__`

/** Who owns a key in a conflict: the manual wildcards folder, the managed set, or the file name of a pack. */
export function wildcardOwnerName(owner: string): string {
  if (owner === 'manual') return t('wildcards.owner.manual')
  if (owner === 'managed') return t('wildcards.owner.managed')
  return owner.replace(/\\/g, '/').split('/').pop() || owner
}
