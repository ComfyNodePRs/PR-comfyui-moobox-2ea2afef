/**
 * Letters of the alphabet bar. The values are the backend's `first_letter`
 * buckets (manager/core/natural.py `letter_bucket`), taken from the
 * first character of the display name that name sort uses: A-Z a Latin
 * letter case-insensitively, `#` a digit, `漢` a CJK character and `@`
 * anything else (symbols, other scripts such as Cyrillic or Greek, accented
 * capitals).
 */

import type { MessageKey } from '@/i18n'

export const ALPHABET: string[] = ['#', ...'ABCDEFGHIJKLMNOPQRSTUVWXYZ', '@', '漢']

const SPECIAL: Record<string, MessageKey> = { '#': 'alpha.digits', '@': 'alpha.other', 漢: 'alpha.cjk' }

/** Message key and params of a letter's accessible name. */
export function letterLabel(letter: string): { key: MessageKey; params?: Record<string, string> } {
  const key = SPECIAL[letter]
  return key ? { key } : { key: 'alpha.letter', params: { letter } }
}
