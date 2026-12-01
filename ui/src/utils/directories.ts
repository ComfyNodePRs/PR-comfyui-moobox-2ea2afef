import { ApiError } from '@/api/http'
import type { PathCheck } from '@/api/directories'
import type { MessageKey } from '@/i18n'

const CREATE_ERRORS: Record<string, MessageKey> = {
  name_required: 'picker.err.nameRequired',
  name_invalid: 'picker.err.nameInvalid',
  already_exists: 'picker.err.alreadyExists',
  permission_denied: 'picker.err.permissionDenied',
}

/** Text for a failed create-directory call: its error code, else the backend's message. */
export function createErrorText(error: unknown, translate: (key: MessageKey) => string): string {
  const code = error instanceof ApiError && error.payload && typeof error.payload === 'object' ? (error.payload as { error_code?: string }).error_code : undefined
  if (code && CREATE_ERRORS[code]) return translate(CREATE_ERRORS[code])
  return (error as Error).message
}

const CHECK_ERRORS: Record<NonNullable<PathCheck['error_code']>, MessageKey> = {
  path_not_found: 'picker.check.notFound',
  not_a_directory: 'picker.check.notDirectory',
  not_a_file: 'picker.check.notFile',
  not_readable: 'picker.check.notReadable',
  not_writable: 'picker.check.notWritable',
}

/** Message key for the line under a path field; the success key when the path is fine. */
export function checkMessage(check: PathCheck, file: boolean): MessageKey {
  if (check.error_code) return CHECK_ERRORS[check.error_code]
  return file ? 'picker.check.okFile' : 'picker.check.ok'
}

/** Last two segments of a path for a compact title; the full path stays in a title attribute. */
export function middleTruncate(path: string, max = 56): string {
  if (path.length <= max) return path
  const keep = Math.floor((max - 1) / 2)
  return `${path.slice(0, keep)}…${path.slice(path.length - keep)}`
}
