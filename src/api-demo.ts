import type { PanelState, ScheduleRequest } from './api'

export function isDemoMode(): boolean {
  return location.search.includes('demo=1') || location.hostname.endsWith('github.io')
}

export function demoState(): PanelState {
  const now = Math.floor(Date.now() / 1000)
  const alarmEpoch = now + 300
  const iso = (epoch: number) => new Date(epoch * 1000).toISOString()

  return {
    host: {
      name: 'rtcwake-demo',
      kernel: '6.8.0-demo',
      pve_version: 'PVE 8.2 (demo)',
      uptime_seconds: 86_400,
      now,
      now_iso: iso(now),
      timezone: 'Asia/Shanghai',
    },
    rtc: {
      device: '/dev/rtc0',
      present: true,
      alarm_epoch: alarmEpoch,
      alarm_iso: iso(alarmEpoch),
      alarm_in_seconds: 300,
      rtc_now: now,
    },
    rtcwake: {
      path: '/usr/sbin/rtcwake',
      available: true,
    },
    permission: {
      root: true,
      can_schedule: true,
      reason: null,
    },
    history: [
      {
        id: 'demo-delay',
        created_at: now - 7_200,
        created_iso: iso(now - 7_200),
        mode: 'delay',
        action: 'off',
        requested_seconds: 3_600,
        target_epoch: now - 3_600,
        target_iso: iso(now - 3_600),
        status: 'completed',
        detail: '延时 1 小时后关闭 RTC 闹钟（演示记录）',
      },
      {
        id: 'demo-at',
        created_at: now - 5_400,
        created_iso: iso(now - 5_400),
        mode: 'at',
        action: 'off',
        requested_seconds: null,
        target_epoch: now - 1_800,
        target_iso: iso(now - 1_800),
        status: 'completed',
        detail: '在指定时间关闭 RTC 闹钟（演示记录）',
      },
      {
        id: 'demo-no',
        created_at: now - 1_200,
        created_iso: iso(now - 1_200),
        mode: 'delay',
        action: 'no',
        requested_seconds: 1_200,
        target_epoch: now + 1_200,
        target_iso: iso(now + 1_200),
        status: 'scheduled',
        detail: '延时 20 分钟后设置闹钟但不关闭（演示记录）',
      },
    ],
    pending_window: null,
  }
}

export function demoSchedule(
  payload: ScheduleRequest,
): { id: string; message: string; target_epoch: number } {
  const now = Math.floor(Date.now() / 1000)
  const targetEpoch =
    payload.mode === 'delay'
      ? now + payload.seconds
      : payload.mode === 'window'
        ? payload.wake_at
        : payload.at

  return {
    id: `demo-${Date.now()}`,
    message: '设置成功（演示模式）',
    target_epoch: targetEpoch,
  }
}

export function demoCancel(): { message: string } {
  return { message: '已取消定时唤醒（演示模式）' }
}
