/**
 * English strings of the recipe re-import ("Re-import from source"). Merged
 * into the single table in ./index.ts.
 */

export const reimportMessages = {
  'reimport.open': 'Re-import from source',
  'reimport.hint': 'Rebuild this recipe from its source image with the current parser',
  'reimport.short': 'Re-import',
  'reimport.title': 'Re-import "{name}" from its source?',
  'reimport.bulkTitle': 'Re-import {count} recipes from their source?',
  'reimport.message': 'The title, tags and favorite are kept. The LoRA list, checkpoint and generation data are rebuilt from the source image, so manual reconnects are lost. The recipe gets a new id.',
  'reimport.messageKept': 'The previous version stays in Recently deleted for {days}.',
  'reimport.confirm': 'Re-import',
  'reimport.bulkConfirm': 'Re-import {count} recipes',
  'reimport.job': 'Re-importing recipes',
  'reimport.done': '"{name}" re-imported.',
  'reimport.failed': 'Re-import failed: {error}',
  'reimport.bulkDone': '{count} recipes re-imported.',
  'reimport.bulkPartial': '{ok} of {total} recipes re-imported, {failed} failed: {error}',
  'reimport.bulkFailed': 'No recipe could be re-imported: {error}',
} as const
