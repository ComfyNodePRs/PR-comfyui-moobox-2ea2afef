/**
 * Server folder browsing for the directory picker and the path validation of
 * the Settings path fields. All three routes are POST (see ui/README.md,
 * "Directory picker").
 */

import { request } from './http'

export interface DirectoryEntry {
  name: string
  path: string
  is_parent?: boolean
}

export interface DirectoryListing {
  /** Empty at the virtual Windows drive list. */
  current_path: string
  /** `null` at a POSIX root; `__drives__` above a Windows drive root. */
  parent_path: string | null
  directories: DirectoryEntry[]
}

export interface PathCheck {
  path: string
  exists: boolean
  is_directory: boolean
  readable: boolean
  writable: boolean
  error_code: 'path_not_found' | 'not_a_directory' | 'not_a_file' | 'not_readable' | 'not_writable' | null
}

export const directoriesApi = {
  /** An empty path lets the server choose the user's home folder. */
  browse: (path: string) => request<DirectoryListing>('browse-directory', { method: 'POST', body: { path } }),
  create: (path: string, name: string) => request<{ path: string; name: string }>('create-directory', { method: 'POST', body: { path, name } }),
  validate: (path: string, expect: 'directory' | 'file' = 'directory') => request<PathCheck>('validate-path', { method: 'POST', body: { path, expect } }),
}
