export interface HostInfo {
  name: string
  kernel: string
  pve_version: string | null
  uptime_seconds: number
  now: number
  now_iso: string
  timezone: string
}

export interface RtcInfo {
  device: string
  present: boolean
  alarm_epoch: number | null
  alarm_iso: string | null
  alarm_in_seconds: number | null
  rtc_now: number | null
}

export interface RtcwakeInfo {
  path: string
  available: boolean
}

export interface PermissionInfo {
  root: boolean
  can_schedule: boolean
  reason: string | null
}

export interface HistoryEntry {
  id: string
  created_at: number
  created_iso: string
  mode: 'delay' | 'at' | 'window'
  action: 'off' | 'no'
  requested_seconds: number | null
  target_epoch: number
  target_iso: string
  status: string
  detail: string
  off_epoch?: number
  off_iso?: string
}

export interface PendingWindow {
  off_epoch: number
  off_iso: string | null
  wake_epoch: number
  wake_iso: string | null
  entry_id?: string
}

export interface PanelState {
  host: HostInfo
  rtc: RtcInfo
  rtcwake: RtcwakeInfo
  permission: PermissionInfo
  history: HistoryEntry[]
  pending_window: PendingWindow | null
}

export type ScheduleRequest =
  | { mode: 'delay'; seconds: number; action: 'off' | 'no' }
  | { mode: 'at'; at: number; action: 'off' | 'no' }
  | { mode: 'window'; off_at: number; wake_at: number }

export interface ApiError {
  error: string
  code?: string
}

export class RequestError extends Error {
  code: string
  status: number

  constructor(message: string, status: number, code = 'UNKNOWN') {
    super(message)
    this.name = 'RequestError'
    this.status = status
    this.code = code
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(path, {
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json', ...(init.headers || {}) },
    ...init,
  })

  if (response.status === 204) {
    return undefined as T
  }

  const text = await response.text()
  const payload = text ? JSON.parse(text) : {}

  if (!response.ok) {
    const body = payload as ApiError
    throw new RequestError(body.error || `HTTP ${response.status}`, response.status, body.code)
  }

  return payload as T
}

export function login(token: string): Promise<void> {
  return request<void>('/api/login', { method: 'POST', body: JSON.stringify({ token }) })
}

export function logout(): Promise<void> {
  return request<void>('/api/logout', { method: 'POST' })
}

export function fetchState(): Promise<PanelState> {
  return request<PanelState>('/api/state')
}

export function schedule(
  body: ScheduleRequest,
): Promise<{ id: string; message: string; target_epoch: number }> {
  return request('/api/schedule', { method: 'POST', body: JSON.stringify(body) })
}

export function cancel(): Promise<{ message: string }> {
  return request('/api/cancel', { method: 'POST' })
}

export function formatDuration(seconds: number | null): string {
  if (seconds === null || Number.isNaN(seconds)) return '--'
  const total = Math.max(0, Math.floor(seconds))
  const days = Math.floor(total / 86400)
  const hours = Math.floor((total % 86400) / 3600)
  const minutes = Math.floor((total % 3600) / 60)
  const secs = total % 60

  if (days > 0) return `${days} 天 ${hours} 小时`
  if (hours > 0) return `${hours} 小时 ${minutes} 分`
  if (minutes > 0) return `${minutes} 分 ${String(secs).padStart(2, '0')} 秒`
  return `${secs} 秒`
}

export function formatClock(epoch: number | null): string {
  if (!epoch) return '--'
  return new Date(epoch * 1000).toLocaleTimeString('zh-CN', { hour12: false })
}

export function formatDateTime(epoch: number | null): string {
  if (!epoch) return '--'
  return new Date(epoch * 1000).toLocaleString('zh-CN', { hour12: false })
}
