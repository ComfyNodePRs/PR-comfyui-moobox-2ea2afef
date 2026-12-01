/**
 * Column maths shared by the virtual card grid and its loading skeleton, so
 * both always use the same number of columns (no layout jump when the data
 * arrives).
 */

/** Below this content width the grid always allows two columns, whatever the card-size slider says. */
export const PHONE_GRID_WIDTH = 640

export function effectiveMinWidth(width: number, gap: number, minItemWidth: number): number {
  return width > 0 && width < PHONE_GRID_WIDTH ? Math.min(minItemWidth, (width - gap) / 2) : minItemWidth
}

export function gridColumns(width: number, gap: number, minItemWidth: number): number {
  return Math.max(1, Math.floor((width + gap) / (effectiveMinWidth(width, gap, minItemWidth) + gap)))
}

export type GridLayout = 'grid' | 'list'

/** Token values the layout depends on (read from the CSS custom properties by VirtualGrid). */
export interface LayoutTokens {
  /** --lm-card-aspect as width / height. */
  aspect: number
  /** --lm-card-gap in px. */
  cardGap: number
  /** --lm-row-height in px (list rows). */
  rowHeight: number
  /** --lm-row-gap in px (list rows). */
  rowGap: number
}

export interface GridMetrics {
  columns: number
  gap: number
  itemWidth: number
  itemHeight: number
}

/**
 * Cell geometry of the virtual grid and its skeleton. `grid`: columns from the
 * card-size slider, height from the card aspect plus `extraHeight` px for the
 * text below the image. `list`: one full-width column of fixed-height rows
 * (the slider and `extraHeight` do not apply).
 */
export function gridMetrics(layout: GridLayout, width: number, minItemWidth: number, tokens: LayoutTokens, extraHeight = 0): GridMetrics {
  const safeWidth = Math.max(0, width)
  if (layout === 'list') {
    return { columns: 1, gap: Math.max(0, tokens.rowGap), itemWidth: safeWidth, itemHeight: Math.max(1, tokens.rowHeight) }
  }
  const gap = Math.max(0, tokens.cardGap)
  const columns = gridColumns(safeWidth, gap, minItemWidth)
  const itemWidth = (safeWidth - gap * (columns - 1)) / columns
  return { columns, gap, itemWidth, itemHeight: Math.max(40, itemWidth / tokens.aspect) + Math.max(0, extraHeight) }
}

/** Text block under a card image, in px at the 16px root: `pt-[0.5rem]` plus one `h-[1.25rem]` line per shown row. */
export const CARD_TEXT_PADDING = 8
export const CARD_TEXT_LINE = 20

export function cardTextHeight(lines: number): number {
  return lines > 0 ? CARD_TEXT_PADDING + lines * CARD_TEXT_LINE : 0
}

/** Top offset of the row that holds item `index`. */
export function rowTop(index: number, metrics: GridMetrics): number {
  return Math.floor(index / metrics.columns) * (metrics.itemHeight + metrics.gap)
}

/** A token length ("56px", "40", "3.5rem") in px, or `fallback`; `rem` uses the root font size `remPx`. */
export function parseLength(value: string, fallback: number, remPx = 16): number {
  const parsed = Number.parseFloat(value)
  if (!Number.isFinite(parsed)) return fallback
  return value.trim().endsWith('rem') ? parsed * remPx : parsed
}

/**
 * What `VirtualGrid.vue` exposes to its page (`defineExpose`). Declared here
 * because `InstanceType<typeof VirtualGrid>` does not work for a generic
 * component; pages type their template ref with this interface.
 */
export interface VirtualGridExposed {
  scrollToTop(): void
  scrollToIndex(index: number): void
  scrollTo(top: number): void
  scrollOffset(): number
  /** First item of the top visible row and the pixels scrolled into that row (refresh scroll anchor). */
  anchor(): { index: number; offset: number }
  /** Scroll so the row of `index` starts `offset` pixels above the viewport top. */
  scrollToAnchor(index: number, offset: number): void
}

/** Scroll anchor for a scroll offset: the first item of the row at the top, and how far that row is scrolled. */
export function anchorAt(scrollTop: number, metrics: GridMetrics): { index: number; offset: number } {
  const stride = metrics.itemHeight + metrics.gap
  const row = stride > 0 ? Math.max(0, Math.floor(scrollTop / stride)) : 0
  return { index: row * metrics.columns, offset: Math.max(0, scrollTop - row * stride) }
}

/** Height of a section header row in px at the 16px root (scaled with the text size like the card width). */
export const SECTION_HEADER_HEIGHT = 36

/** One section of a grouped list (`sections` of the list response): the whole filtered set, not only the loaded pages. */
export interface GridSection {
  key: string
  count: number
}

/** A rendered row: a section header, or the items `first` .. `last - 1` of one grid row. */
export interface GridRow {
  top: number
  height: number
  /** Section index, -1 when the list has no sections. */
  section: number
  header: boolean
  first: number
  last: number
}

/** Row geometry of the loaded items, with or without section headers (header rows are full width and `headerHeight` tall). */
export interface RowLayout {
  rowCount: number
  /** Total height in px (no trailing gap). */
  height: number
  at(row: number): GridRow
  /** The row that covers `offset` px from the top (clamped to the first / last row). */
  rowAtOffset(offset: number): number
  /** The item row that holds item `index`. */
  rowOfItem(index: number): number
  /** Loaded items per section, in order (empty without sections). */
  sizes: number[]
}

/**
 * Rows of `count` loaded items. Without `sections` the rows are uniform (plain
 * arithmetic, whatever the item count). With them, every section that has a
 * loaded item gets a header row followed by its item rows; each section starts
 * a new row, so a short last row is not filled from the next section. Items past
 * the sections' total (a response that is not in step) follow without a header.
 */
export function buildRows(count: number, sections: GridSection[] | undefined, metrics: GridMetrics, headerHeight: number): RowLayout {
  const { columns, gap, itemHeight } = metrics
  if (!sections?.length) {
    const stride = itemHeight + gap
    const rowCount = Math.ceil(count / columns)
    const clamp = (row: number) => Math.min(Math.max(0, row), Math.max(0, rowCount - 1))
    return {
      rowCount,
      height: Math.max(0, rowCount * stride - gap),
      sizes: [],
      at: (row) => ({ top: row * stride, height: itemHeight, section: -1, header: false, first: row * columns, last: Math.min(count, (row + 1) * columns) }),
      rowAtOffset: (offset) => (stride > 0 ? clamp(Math.floor(offset / stride)) : 0),
      rowOfItem: (index) => Math.floor(index / columns),
    }
  }
  const rows: GridRow[] = []
  const sizes: number[] = []
  let top = 0
  let start = 0
  const push = (row: Omit<GridRow, 'top'>) => {
    rows.push({ ...row, top })
    top += row.height + gap
  }
  const place = (section: number, size: number, header: boolean) => {
    if (header) push({ height: headerHeight, section, header: true, first: start, last: start })
    for (let first = start; first < start + size; first += columns) {
      push({ height: itemHeight, section, header: false, first, last: Math.min(start + size, first + columns) })
    }
    start += size
  }
  sections.forEach((section, index) => {
    const size = Math.max(0, Math.min(section.count, count - start))
    sizes.push(size)
    if (size > 0) place(index, size, true)
  })
  if (start < count) {
    sizes.push(count - start)
    place(sections.length, count - start, false)
  }
  const last = rows[rows.length - 1]
  const search = (matches: (row: GridRow) => boolean, fallback: number) => {
    let low = 0
    let high = rows.length - 1
    let found = fallback
    while (low <= high) {
      const mid = (low + high) >> 1
      if (matches(rows[mid])) {
        found = mid
        low = mid + 1
      } else high = mid - 1
    }
    return found
  }
  return {
    rowCount: rows.length,
    height: last ? last.top + last.height : 0,
    sizes,
    at: (row) => rows[row],
    rowAtOffset: (offset) => search((row) => row.top <= offset, 0),
    // The last row that starts at or before the item is its item row: a header shares `first` with the row after it.
    rowOfItem: (index) => search((row) => row.first <= index, 0),
  }
}

/** Top offset of the item row that holds item `index`. */
export function itemRowTop(index: number, layout: RowLayout): number {
  return layout.at(layout.rowOfItem(index)).top
}

/** Scroll anchor in a row layout: the first item of the row at `scrollTop` (of the section's first row for a header) and the signed distance from that item row's top. */
export function anchorInRows(scrollTop: number, layout: RowLayout): { index: number; offset: number } {
  if (!layout.rowCount) return { index: 0, offset: 0 }
  const row = layout.at(layout.rowAtOffset(scrollTop))
  return { index: row.first, offset: scrollTop - itemRowTop(row.first, layout) }
}
