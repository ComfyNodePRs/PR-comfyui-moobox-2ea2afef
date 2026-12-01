/**
 * Keyboard movement in the virtual grid (VirtualGrid.vue): the grid is one tab
 * stop. Only the active item's primary button (`data-grid-primary`) has
 * `tabindex="0"`; the arrows, Home / End and PageUp / PageDown move the active
 * item by the grid's column count, scroll its row into view and focus it
 * again once the window has rendered it. The active item is tracked by key,
 * so it survives row recycling. Item actions (Space, Enter, S, C, F, Delete)
 * are the page's: it reads the item of a key event with `gridKeyOf`.
 */
import { nextTick, type Ref } from 'vue'

/** Marks the button that carries an item (focused by the grid). */
export const GRID_PRIMARY = 'data-grid-primary'

export interface GridShape {
  columns: number
  count: number
  /** Whole rows in the viewport (PageUp / PageDown). */
  pageRows: number
  /** Loaded items per section: every section starts a new row, so up / down move within and across them. */
  sections?: number[]
}

/** One row up (-1) or down (+1) from `index`, keeping the column; `index` itself at the first / last row. */
function stepRow(index: number, direction: 1 | -1, columns: number, count: number, sections?: number[]): number {
  if (!sections?.length) {
    const next = index + direction * columns
    return next >= 0 && next < count ? next : index
  }
  let start = 0
  for (let section = 0; section < sections.length; section++) {
    const size = sections[section]
    if (index >= start + size) {
      start += size
      continue
    }
    const column = (index - start) % columns
    const inside = index - start + direction * columns
    if (inside >= 0 && inside < size) return start + inside
    if (direction > 0) {
      const next = start + size
      return section + 1 < sections.length ? Math.min(next + column, next + sections[section + 1] - 1, next + columns - 1) : index
    }
    if (section === 0) return index
    const previous = start - sections[section - 1]
    const lastRow = Math.floor((sections[section - 1] - 1) / columns) * columns
    return Math.min(previous + lastRow + column, start - 1)
  }
  return index
}

/** The index a movement key leads to from `index`, or null when the key is not a movement key. */
export function gridStep(index: number, key: string, shape: GridShape): number | null {
  const { columns, count } = shape
  if (count <= 0) return null
  const page = Math.max(1, shape.pageRows) * columns
  const rows = (direction: 1 | -1) => {
    let next = index
    for (let step = 0; step < Math.max(1, shape.pageRows); step++) next = stepRow(next, direction, columns, count, shape.sections)
    return next
  }
  const clamp = (value: number) => Math.min(count - 1, Math.max(0, value))
  switch (key) {
    case 'ArrowRight':
      return clamp(index + 1)
    case 'ArrowLeft':
      return clamp(index - 1)
    case 'ArrowDown':
      // The last row may be short: stay put rather than jump to an item that is not below.
      return stepRow(index, 1, columns, count, shape.sections)
    case 'ArrowUp':
      return stepRow(index, -1, columns, count, shape.sections)
    case 'Home':
      return 0
    case 'End':
      return count - 1
    case 'PageDown':
      return shape.sections?.length ? rows(1) : clamp(index + page)
    case 'PageUp':
      return shape.sections?.length ? rows(-1) : clamp(index - page)
    default:
      return null
  }
}

/** Key of the grid item an event happened in (`data-grid-key` on its cell), or null outside the items. */
export function gridKeyOf(target: EventTarget | null): string | null {
  const cell = (target as Element | null)?.closest?.('[data-grid-key]')
  return cell instanceof HTMLElement ? (cell.dataset.gridKey ?? null) : null
}

export interface GridKeyboardOptions {
  root: Readonly<Ref<HTMLElement | null>>
  keys: () => string[]
  shape: () => Omit<GridShape, 'count'>
  activeKey: Ref<string | null | undefined>
  scrollToIndex: (index: number) => void
}

export function useGridKeyboard(options: GridKeyboardOptions) {
  function focusKey(key: string): void {
    const cells = options.root.value?.querySelectorAll<HTMLElement>('[data-grid-key]') ?? []
    const cell = [...cells].find((entry) => entry.dataset.gridKey === key)
    cell?.querySelector<HTMLElement>(`[${GRID_PRIMARY}]`)?.focus({ preventScroll: true })
  }

  async function onKeydown(event: KeyboardEvent): Promise<void> {
    if (event.defaultPrevented || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return
    const target = event.target as Element | null
    if (!target?.hasAttribute?.(GRID_PRIMARY)) return
    const keys = options.keys()
    const index = keys.indexOf(gridKeyOf(target) ?? '')
    if (index < 0) return
    const next = gridStep(index, event.key, { ...options.shape(), count: keys.length })
    if (next === null) return
    event.preventDefault()
    options.activeKey.value = keys[next]
    options.scrollToIndex(next)
    await nextTick()
    focusKey(keys[next])
  }

  /** Focus entering an item (Tab, click) makes it the active one. */
  function onFocusin(event: FocusEvent): void {
    const key = gridKeyOf(event.target)
    if (key !== null && key !== options.activeKey.value) options.activeKey.value = key
  }

  return { onKeydown, onFocusin, focusKey }
}
