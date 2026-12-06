import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type { ActionResult, EntryRow, OverviewResult, PageResult } from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters)
  query.set('size', '200')
  const items: EntryRow[] = []
  for (let page = 1; ; page++) {
    query.set('page', String(page))
    const response = await request(`/api/${key}?${query}`)
    if (!response.ok) throw new Error('业务数据读取失败')
    const result: PageResult = await response.json()
    items.push(...result.items)
    if (!result.items.length || items.length >= result.total) {
      return { ...result, items, total: items.length }
    }
  }
}

export async function createEntry(
  key: string,
  values: Record<string, string>,
): Promise<ActionResult> {
  const response = await request(`/api/${key}`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

export async function runAction(
  key: string,
  id: number,
  action: string,
  values?: Record<string, string>,
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action, values }),
  })
  return await response.json()
}

/** 外业瓶签提交：走幂等端点，同一瓶签号重投不会产生第二条记录。 */
export async function submitBottle(
  values: Record<string, string>,
): Promise<ActionResult> {
  const response = await request('/api/field-work/bottle-submissions', {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

/** 交还后凭旧瓶签号追溯尚未受理的提交与当前提交资格。 */
export async function traceBottle(
  bottleNo: string,
  team?: string,
): Promise<import('@/data/types').BottleTrace> {
  const query = new URLSearchParams()
  if (team) query.set('team', team)
  const suffix = query.toString() ? `?${query.toString()}` : ''
  const response = await request(`/api/field-work/bottles/${encodeURIComponent(bottleNo)}/trace${suffix}`)
  if (!response.ok) throw new Error('旧号追溯失败')
  return await response.json()
}

/** 查询某测组在指定（地块，点位）的当前瓶签提交资格。 */
export async function fetchEligibility(
  plot: string,
  point: string,
  team: string,
): Promise<import('@/data/types').Eligibility> {
  const query = new URLSearchParams({ plot, point, team })
  const response = await request(`/api/field-work/eligibility?${query.toString()}`)
  if (!response.ok) throw new Error('提交资格查询失败')
  return await response.json()
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}/export?${query}`)
  if (!response.ok) throw new Error('业务数据导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${key}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function loadOverview(): Promise<OverviewResult> {
  const response = await request('/api/overview')
  if (!response.ok) throw new Error('运营概览读取失败')
  return await response.json()
}
