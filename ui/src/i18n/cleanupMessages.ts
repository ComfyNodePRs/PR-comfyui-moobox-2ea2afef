/**
 * English strings of the example-image folder clean-up (Settings > Example
 * images). Merged into the single table in ./index.ts.
 */

export const cleanupMessages = {
  'cleanup.button': 'Clean up folders…',
  'cleanup.hint': 'Moves folders that belong to no model, and empty ones, out of the example images folder.',
  'cleanup.confirmTitle': 'Clean up example image folders',
  'cleanup.confirmMessage': 'Folders without a model, and empty folders, are moved to "_deleted" inside the example images folder. Nothing is deleted.',
  'cleanup.confirm': 'Move folders',
  'cleanup.job': 'Cleaning up example image folders',
  'cleanup.running': 'Cleaning up…',
  'cleanup.nothing': 'Nothing to clean up ({checked} folders checked).',
  'cleanup.moved': '{total} moved ({empty} empty, {orphaned} without a model) of {checked} folders checked.',
  'cleanup.skipped': '{count} skipped (not model folders).',
  'cleanup.movedTo': 'Moved to',
  'cleanup.copyPath': 'Copy path',
  'cleanup.failures': '{count} folders could not be moved.',
  'cleanup.err.path_not_configured': 'No example images folder is set. Set it above and save first.',
  'cleanup.err.path_not_found': 'The example images folder does not exist on the server.',
  'cleanup.err.generic': 'Clean-up failed: {error}',
} as const
