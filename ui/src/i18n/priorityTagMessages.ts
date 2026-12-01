/**
 * English strings of the priority-tag help, validation and suggestions.
 * Merged into the single table in ./index.ts.
 */

export const priorityTagMessages = {
  'ptags.help.toggle': 'Format of priority tags',
  'ptags.help.syntax': 'One tag per entry, separated by commas or new lines, highest priority first. An entry can list aliases in parentheses, separated by |: tag(alias1|alias2). Any model tag matching an alias counts as the tag.',
  'ptags.help.example': 'character(characters|girl), style(art style), concept',
  'ptags.help.drives': 'The first matching tag is {first_tag} in path templates and auto-organize. Models without a match go to the unsorted folder when that fallback is on.',
  'ptags.err.empty': 'Entry {index} has no tag name.',
  'ptags.err.duplicate': '"{tag}" is listed more than once.',
  'ptags.suggest': 'Priority tags',
  'ptags.suggestAdd': 'Add tag {tag}',
} as const
