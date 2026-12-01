/**
 * English strings of the directory picker and the path check under the
 * Settings path fields. Merged into the single table in ./index.ts.
 */

export const pickerMessages = {
  'picker.title': 'Choose a folder',
  'picker.drives': 'Drives',
  'picker.up': 'Up one level',
  'picker.pathLabel': 'Folder path',
  'picker.go': 'Go',
  'picker.folders': 'Folders',
  'picker.openFolder': 'Open {name}',
  'picker.noFolders': 'No sub-folders here.',
  'picker.newFolder': 'New folder',
  'picker.newName': 'Name of the new folder',
  'picker.create': 'Create',
  'picker.select': 'Select this folder',
  'picker.browse': 'Browse…',
  'picker.err.nameRequired': 'Enter a folder name.',
  'picker.err.nameInvalid': 'The folder name contains invalid characters.',
  'picker.err.alreadyExists': 'A folder with this name already exists.',
  'picker.err.permissionDenied': 'Permission denied.',
  'picker.check.ok': 'Folder found and writable.',
  'picker.check.okFile': 'File found.',
  'picker.check.notFound': 'Not found on the server.',
  'picker.check.notDirectory': 'This is a file, not a folder.',
  'picker.check.notFile': 'This is not a file.',
  'picker.check.notReadable': 'Found, but not readable.',
  'picker.check.notWritable': 'Found, but not writable.',
} as const
