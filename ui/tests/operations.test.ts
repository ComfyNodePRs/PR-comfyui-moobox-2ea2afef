/**
 * Dry-run plans and the operation log (Phase 9 item 4): the request builders,
 * the plan helpers and the PlanList renderer, the move preview step and the
 * History list of the Activity panel. Nothing here touches a real backend.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { DOMWrapper, flushPromises, mount } from '@vue/test-utils'
import { setFetch } from '@/api/http'
import { createModelApi, operationsApi } from '@/api/endpoints'
import type { ModelItem, OperationRecord, PlanItem } from '@/api/types'
import ActivityPanel from '@/components/ActivityPanel.vue'
import MoveDialog from '@/components/MoveDialog.vue'
import ConfirmDialog from '@/components/ConfirmDialog.vue'
import PlanList from '@/components/PlanList.vue'
import { useConfirm, useToasts } from '@/composables/useFeedback'
import { useModelActions } from '@/composables/useModelActions'
import { actionableCount, fetchPlan, groupPlan, planProblem, reasonText } from '@/utils/plan'
import { setBasePathsForTesting } from '@/utils/basePath'

const body = () => new DOMWrapper(document.body)
const json = (value: unknown, status = 200) =>
  new Response(JSON.stringify(value), { status, headers: { 'Content-Type': 'application/json' } })

function call(fetchMock: ReturnType<typeof vi.fn>, index = -1) {
  const [url, init] = fetchMock.mock.calls.at(index) as [string, RequestInit]
  return { url, method: init.method ?? 'GET', body: init.body ? JSON.parse(String(init.body)) : undefined }
}

const move = (source: string, target: string | null, status: PlanItem['status'] = 'ok', reason: string | null = null): PlanItem => ({
  op: 'move',
  source,
  target,
  status,
  reason,
})

const record = (id: string, patch: Partial<OperationRecord> = {}): OperationRecord => ({
  id,
  ts: 1790000000,
  op: 'move',
  model_type: 'loras',
  summary: { total: 1, ok: 1, failed: 0, skipped: 0 },
  items: [{ source: 'D:/loras/a.safetensors', target: 'D:/loras/x/a.safetensors', status: 'ok', error: null }],
  items_truncated: false,
  ...patch,
})

beforeEach(() => setBasePathsForTesting({ appBase: 'http://host/lm-ui/', appPath: '/lm-ui/', mountPrefix: '' }))
afterEach(() => {
  setFetch(null)
  setBasePathsForTesting(null)
  document.body.innerHTML = ''
})

describe('plan helpers', () => {
  const items = [
    move('a', 'b'),
    move('c', 'c2', 'conflict', 'renamed_on_conflict'),
    { ...move('d', null, 'conflict', 'target_exists'), op: 'rename' },
    move('e', null, 'error', 'source_missing'),
    move('f', 'f', 'skip', 'same_directory'),
  ]

  it('groups by status and counts what a real run would act on', () => {
    const groups = groupPlan(items)
    expect(Object.fromEntries(Object.entries(groups).map(([key, list]) => [key, list.length]))).toEqual({ conflict: 2, error: 1, ok: 1, skip: 1 })
    // A rename into a taken name fails; a move into a taken name is saved under another name.
    expect(actionableCount(items)).toBe(2)
  })

  it('explains a reason, naming the new file for an auto-rename, and falls back to the backend text', () => {
    expect(reasonText(move('x', 'D:/l/dest/beta-bbbb.safetensors', 'conflict', 'renamed_on_conflict'))).toContain('beta-bbbb.safetensors')
    expect(reasonText({ ...move('x', null, 'error', 'weird_code'), message: 'Backend says no' })).toBe('Backend says no')
    expect(reasonText(move('x', null, 'error', 'weird_code'))).toBe('weird_code')
    expect(reasonText(move('x', 'y'))).toBe('')
  })
})

describe('dry-run and log requests', () => {
  const fetchMock = vi.fn()
  beforeEach(() => {
    fetchMock.mockReset()
    fetchMock.mockImplementation(async () => json({ success: true, dry_run: true, summary: {}, plan: [] }))
    setFetch(fetchMock)
  })

  it('send dry_run=true to the existing write routes', async () => {
    const api = createModelApi('loras')
    await api.planMove(['a', 'b'], 'D:/loras/x')
    expect(call(fetchMock)).toEqual({ url: '/api/lm/loras/move_models_bulk', method: 'POST', body: { file_paths: ['a', 'b'], target_path: 'D:/loras/x', dry_run: true } })
    await api.planMove(['a'], 'D:/loras', true)
    expect(call(fetchMock).body).toMatchObject({ use_default_paths: true, dry_run: true })
    await api.planRename('a', 'b')
    expect(call(fetchMock)).toEqual({ url: '/api/lm/loras/rename', method: 'POST', body: { file_path: 'a', new_file_name: 'b', dry_run: true } })
    await api.planDelete(['a'])
    expect(call(fetchMock)).toEqual({ url: '/api/lm/loras/bulk-delete', method: 'POST', body: { file_paths: ['a'], dry_run: true } })
    await api.planRenameFolder('D:/loras/old', 'new')
    expect(call(fetchMock)).toEqual({ url: '/api/lm/loras/rename-folder', method: 'POST', body: { folder_path: 'D:/loras/old', new_name: 'new', dry_run: true } })
  })

  it('the real requests stay free of dry_run', async () => {
    const api = createModelApi('loras')
    await api.moveBulk(['a'], 'D:/loras/x')
    await api.bulkDelete(['a'])
    await api.rename('a', 'b')
    for (const [, init] of fetchMock.mock.calls as [string, RequestInit][]) expect(String(init.body)).not.toContain('dry_run')
  })

  it('list the operations with the paging query and clear them with a POST', async () => {
    fetchMock.mockImplementation(async () => json({ success: true, removed: 2 }))
    await operationsApi.list({ limit: 25, before: 'abc', op: 'delete' })
    expect(call(fetchMock).url).toBe('/api/lm/operations?limit=25&before=abc&op=delete')
    await operationsApi.list()
    expect(call(fetchMock).url).toBe('/api/lm/operations')
    await operationsApi.clear()
    expect(call(fetchMock)).toMatchObject({ url: '/api/lm/operations/clear', method: 'POST' })
  })
})

describe('PlanList', () => {
  it('lists conflicts before moves, relative to the library root, with the reason', () => {
    const wrapper = mount(PlanList, {
      props: {
        roots: ['D:/loras'],
        items: [
          move('D:/loras/a.safetensors', 'D:/loras/x/a.safetensors'),
          move('D:/loras/b.safetensors', 'D:/loras/x/b-1234.safetensors', 'conflict', 'renamed_on_conflict'),
          move('D:/loras/c.safetensors', null, 'error', 'source_missing'),
        ],
      },
    })
    const sections = wrapper.findAll('section').map((section) => section.attributes('aria-label'))
    expect(sections).toEqual(['Needs attention', 'Would fail', 'Will run'])
    const conflict = wrapper.get('li[data-status="conflict"]')
    expect(conflict.text()).toContain('b.safetensors')
    expect(conflict.text()).toContain('x/b-1234.safetensors')
    expect(conflict.text()).toContain('saved as "b-1234.safetensors"')
    expect(conflict.text()).not.toContain('D:/loras')
    expect(wrapper.get('li[data-status="error"]').text()).toContain('no longer exists')
  })

  it('caps a long section', () => {
    const items = Array.from({ length: 5 }, (_, index) => move(`a${index}`, `b${index}`))
    const wrapper = mount(PlanList, { props: { items, limit: 2 } })
    expect(wrapper.findAll('li[data-status="ok"]')).toHaveLength(2)
    expect(wrapper.text()).toContain('and 3 more')
  })
})

describe('plans in confirm dialogs', () => {
  afterEach(() => {
    useConfirm().confirmState.value = null
    document.body.innerHTML = ''
  })

  it('the confirm lists the plan below its message, problems first', async () => {
    const wrapper = mount(ConfirmDialog, { attachTo: document.body })
    const items: PlanItem[] = [
      { op: 'delete', source: 'D:/loras/a.safetensors', target: null, status: 'ok', reason: null, disposal: 'trash' },
      { op: 'delete', source: 'D:/x/b.safetensors', target: null, status: 'error', reason: 'outside_roots' },
    ]
    void useConfirm().confirm({ message: 'Delete these?', confirmLabel: 'Delete', danger: true, plan: { items, roots: ['D:/loras'] } })
    await flushPromises()
    const dialog = body().get('[role="alertdialog"]')
    expect(dialog.text()).toContain('Delete these?')
    const list = dialog.get('[data-testid="plan-list"]')
    expect(list.text()).toContain('Would fail')
    expect(list.text()).toContain('Outside the library folders.')
    expect(list.text()).toContain('a.safetensors')
    expect(list.text()).toContain('goes to Recently deleted')
    expect(list.text().indexOf('Would fail')).toBeLessThan(list.text().indexOf('Will run'))
    wrapper.unmount()
  })

  it('without a plan the confirm is the plain text one', async () => {
    const wrapper = mount(ConfirmDialog, { attachTo: document.body })
    void useConfirm().confirm({ message: 'Sure?', confirmLabel: 'Yes' })
    await flushPromises()
    expect(body().find('[data-testid="plan-list"]').exists()).toBe(false)
    wrapper.unmount()
  })

  it('fetchPlan answers null when the dry run fails and tolerates missing roots', async () => {
    const roots = vi.fn().mockRejectedValue(new Error('no roots'))
    const response = { success: true, dry_run: true, summary: {}, plan: [] } as never
    await expect(fetchPlan({ roots }, async () => response)).resolves.toEqual({ response, roots: [] })
    await expect(fetchPlan({ roots }, async () => Promise.reject(new Error('boom')))).resolves.toBeNull()
  })

  it('planProblem names the first item that is not ok', () => {
    expect(planProblem([move('a', 'b')])).toBeNull()
    expect(planProblem([move('a', 'b'), move('c', 'd', 'conflict', 'target_exists')])?.text).toBe('A file or folder with this name already exists.')
  })
})

describe('MoveDialog preview step', () => {
  const item = (name: string): ModelItem => ({
    model_name: name.toUpperCase(),
    file_name: name,
    file_path: `D:/loras/${name}.safetensors`,
    folder: '',
    preview_url: '',
    base_model: 'SDXL',
  })

  it('previews with a dry run first and moves only from the review step', async () => {
    const calls: { url: string; body: Record<string, unknown> | undefined }[] = []
    setFetch(async (url, init) => {
      const path = String(url)
      const body = init?.body ? JSON.parse(String(init.body)) : undefined
      calls.push({ url: path, body })
      if (path.includes('/roots')) return json({ roots: ['D:/loras'] })
      if (path.includes('folder-tree')) return json({ tree: {} })
      if (body?.dry_run) {
        return json({
          success: true,
          dry_run: true,
          summary: { total: 2, ok: 1, skipped: 0, conflicts: 1, errors: 0 },
          plan: [
            move('D:/loras/a.safetensors', 'D:/loras/x/a.safetensors'),
            move('D:/loras/b.safetensors', 'D:/loras/x/b-1234.safetensors', 'conflict', 'renamed_on_conflict'),
          ],
        })
      }
      return json({
        success: true,
        results: [
          { original_file_path: 'D:/loras/a.safetensors', new_file_path: 'D:/loras/x/a.safetensors', success: true },
          { original_file_path: 'D:/loras/b.safetensors', new_file_path: 'D:/loras/x/b-1234.safetensors', success: true },
        ],
      })
    })
    const api = createModelApi('loras')
    const changed = vi.fn()
    const actions = useModelActions(api, { removed: vi.fn(), changed })
    const wrapper = mount(MoveDialog, { props: { items: [item('a'), item('b')], api, actions }, attachTo: document.body })
    await flushPromises()
    await body().get('#move-new-folder').setValue('x')
    await body().get('form').trigger('submit')
    await flushPromises()

    // The dry run went out, nothing moved, the plan shows the conflict.
    const dry = calls.filter((entry) => entry.body?.dry_run)
    expect(dry).toHaveLength(1)
    expect(dry[0].body).toMatchObject({ file_paths: ['D:/loras/a.safetensors', 'D:/loras/b.safetensors'], target_path: 'D:/loras/x' })
    expect(calls.filter((entry) => entry.url.endsWith('move_models_bulk') && !entry.body?.dry_run)).toHaveLength(0)
    expect(body().find('[data-testid="plan-list"]').exists()).toBe(true)
    expect(body().text()).toContain('saved as "b-1234.safetensors"')
    expect(body().get('button[type="submit"]').text()).toBe('Move 2')

    await body().get('form').trigger('submit')
    await flushPromises()
    expect(calls.filter((entry) => entry.url.endsWith('move_models_bulk') && !entry.body?.dry_run)).toHaveLength(1)
    expect(changed).toHaveBeenCalled()
    expect(wrapper.emitted('close')).toBeTruthy()
  })

  it('stays on the choose step and says so when the preview fails', async () => {
    setFetch(async (url) => {
      const path = String(url)
      if (path.includes('/roots')) return json({ roots: ['D:/loras'] })
      if (path.includes('folder-tree')) return json({ tree: {} })
      return json({ success: false, error: 'boom' }, 500)
    })
    const api = createModelApi('loras')
    const actions = useModelActions(api, { removed: vi.fn(), changed: vi.fn() })
    mount(MoveDialog, { props: { items: [item('a')], api, actions }, attachTo: document.body })
    await flushPromises()
    await body().get('#move-new-folder').setValue('x')
    await body().get('form').trigger('submit')
    await flushPromises()
    expect(body().text()).toContain('Could not preview the move')
    expect(body().find('[data-testid="plan-list"]').exists()).toBe(false)
  })
})

describe('History in the Activity panel', () => {
  const stubs = { global: { stubs: { RouterLink: true } } }

  function backend(entries: OperationRecord[], trashBatches: string[] = []) {
    const requests: { url: string; method: string; body?: unknown }[] = []
    setFetch(async (url, init) => {
      const path = String(url)
      requests.push({ url: path, method: init?.method ?? 'GET', body: init?.body ? JSON.parse(String(init.body)) : undefined })
      if (path.includes('/operations/clear')) return json({ success: true, removed: entries.length })
      if (path.includes('/operations')) return json({ success: true, enabled: true, entries, has_more: false })
      if (path.includes('/trash/restore')) return json({ success: true, results: [{ batch_id: trashBatches[0], path: 'x', restored: true, error: null }] })
      if (path.includes('/trash')) return json({ success: true, retention_days: 30, total_bytes: 0, items: trashBatches.map((id) => ({ batch_id: id })) })
      return json({ success: true, is_downloading: false })
    })
    return requests
  }

  it('lists the operations newest first with their summary and files', async () => {
    backend([
      record('1', { op: 'rename', summary: { total: 3, ok: 2, failed: 1, skipped: 0 }, items: [{ source: 'a', target: 'b', status: 'failed', error: 'taken' }] }),
      record('2'),
    ])
    const wrapper = mount(ActivityPanel, stubs)
    await flushPromises()
    const rows = wrapper.findAll('[data-testid="history-list"] > li')
    expect(rows.map((row) => row.attributes('data-op'))).toEqual(['rename', 'move'])
    expect(rows[0].text()).toContain('2 done, 1 failed, 0 skipped')
    expect(rows[0].text()).toContain('taken')
    expect(rows[1].text()).toContain('D:/loras/x/a.safetensors')
  })

  it('offers Restore only for a delete whose batch is still in Recently deleted', async () => {
    const batch = 'a'.repeat(32)
    const requests = backend(
      [
        record('1', { op: 'delete', undo: { batch_id: batch } }),
        record('2', { op: 'delete', undo: { batch_id: 'b'.repeat(32) } }),
        record('3'),
      ],
      [batch],
    )
    const wrapper = mount(ActivityPanel, stubs)
    await flushPromises()
    const rows = wrapper.findAll('[data-testid="history-list"] > li')
    expect(rows[0].find('button').text()).toBe('Restore')
    expect(rows[1].find('button').exists()).toBe(false)
    expect(rows[2].find('button').exists()).toBe(false)

    await rows[0].get('button').trigger('click')
    await flushPromises()
    expect(requests.find((entry) => entry.url.includes('/trash/restore'))).toMatchObject({ method: 'POST', body: { items: [{ batch_id: batch }] } })
    expect(useToasts().toasts.value.at(-1)?.kind).toBe('success')
  })

  it('clears the history after a confirm, and not when it is declined', async () => {
    const requests = backend([record('1')])
    const wrapper = mount(ActivityPanel, stubs)
    await flushPromises()
    const clearButton = () => wrapper.findAll('button').find((button) => button.text() === 'Clear history')!

    const declined = clearButton().trigger('click')
    await flushPromises()
    useConfirm().confirmState.value!.resolve(false)
    await declined
    await flushPromises()
    expect(requests.some((entry) => entry.url.includes('/operations/clear'))).toBe(false)

    const accepted = clearButton().trigger('click')
    await flushPromises()
    useConfirm().confirmState.value!.resolve(true)
    await accepted
    await flushPromises()
    expect(requests.some((entry) => entry.url.includes('/operations/clear') && entry.method === 'POST')).toBe(true)
    expect(wrapper.find('[data-testid="history-list"]').exists()).toBe(false)
    expect(wrapper.text()).toContain('Nothing recorded yet.')
  })

  it('says the history is off when the backend has it disabled', async () => {
    setFetch(async (url) => (String(url).includes('/operations') ? json({ success: true, enabled: false, entries: [], has_more: false }) : json({ success: true })))
    const wrapper = mount(ActivityPanel, stubs)
    await flushPromises()
    expect(wrapper.text()).toContain('The history is off')
  })
})
