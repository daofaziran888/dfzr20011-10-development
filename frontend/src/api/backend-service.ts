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
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action }),
  })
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

// ── 采样用机凭据：借用申请、设备权限与设备读数 ──

export type DevicePermission = {
  device_id: number
  设备编号: string
  设备类型: string
  安装位置: string
  active: EntryRow | null
  pending_requests: EntryRow[]
  history: EntryRow[]
}

export async function submitBorrowRequest(
  values: Record<string, string>,
): Promise<ActionResult & { entry?: EntryRow }> {
  const response = await request('/api/cross/device/borrow-request', {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

export async function listDevicePermissions(): Promise<{ items: DevicePermission[]; total: number }> {
  const response = await request('/api/cross/device/permissions')
  if (!response.ok) throw new Error('设备权限读取失败')
  return await response.json()
}

export async function listDeviceCredentials(
  deviceKey: string,
): Promise<{ 设备编号: string; active: EntryRow | null; items: EntryRow[]; total: number }> {
  const response = await request(`/api/cross/device/${encodeURIComponent(deviceKey)}/credentials`)
  if (!response.ok) throw new Error('用机凭据读取失败')
  return await response.json()
}

export async function registerDeviceReading(
  credentialId: number,
  values: Record<string, string>,
): Promise<ActionResult & { entry?: EntryRow }> {
  const response = await request('/api/cross/water-sample/device-reading', {
    method: 'POST',
    body: JSON.stringify({ credential_id: credentialId, values }),
  })
  return await response.json()
}
