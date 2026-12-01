<script setup lang="ts">
import { computed } from 'vue'
import { formatClock, formatDateTime, formatDuration, type PanelState } from '../api'

const props = defineProps<{ state: PanelState }>()

const alarmActive = computed(() => Boolean(props.state.rtc.alarm_epoch))
const canSchedule = computed(
  () =>
    props.state.permission.can_schedule && props.state.rtc.present && props.state.rtcwake.available,
)

const uptime = computed(() => {
  const total = Math.max(0, Math.floor(props.state.host.uptime_seconds))
  const days = Math.floor(total / 86400)
  const hours = Math.floor((total % 86400) / 3600)
  if (days > 0) return `${days} 天 ${hours} 小时`
  const minutes = Math.floor((total % 3600) / 60)
  return `${hours} 小时 ${minutes} 分`
})

const nextWake = computed(() =>
  props.state.rtc.alarm_epoch ? formatDateTime(props.state.rtc.alarm_epoch) : '未设置',
)
</script>

<template>
  <section class="card card--raised">
    <h2 class="card__title">
      <span>当前唤醒计划</span>
      <span class="badge" :class="alarmActive ? 'badge--ok' : 'badge--off'">
        <span class="dot"></span>{{ alarmActive ? '已布防' : '空闲' }}
      </span>
    </h2>

    <div class="countdown">
      <span class="countdown__value">{{
        alarmActive ? formatDuration(state.rtc.alarm_in_seconds) : '未设置'
      }}</span>
      <span v-if="alarmActive" class="countdown__unit">后触发唤醒</span>
    </div>
    <p class="muted" style="margin: 0 0 22px; font-size: 13px">
      唤醒时刻 {{ nextWake }} · RTC 设备 {{ state.rtc.device }}
    </p>

    <div
      v-if="state.pending_window"
      class="pending-window"
      style="margin: 0 0 20px; padding: 14px 16px; border: 1px solid var(--site-border); border-radius: 10px; background: color-mix(in srgb, var(--site-accent) 8%, transparent)"
    >
      <div style="font-size: 13px; color: var(--site-muted); margin-bottom: 6px">已安排的关机窗口</div>
      <div style="font-size: 15px; font-weight: 700">
        {{ formatDateTime(state.pending_window.off_epoch) }} 关机
        <span style="color: var(--site-accent); margin: 0 6px">→</span>
        {{ formatDateTime(state.pending_window.wake_epoch) }} 开机
      </div>
    </div>

    <div class="grid grid--stats">
      <div class="stat">
        <div class="stat__label">主机</div>
        <div class="stat__value">{{ state.host.name }}</div>
        <div class="stat__hint">{{ state.host.pve_version || state.host.kernel }}</div>
      </div>
      <div class="stat">
        <div class="stat__label">当前时间</div>
        <div class="stat__value">{{ formatClock(state.host.now) }}</div>
        <div class="stat__hint">{{ state.host.timezone }}</div>
      </div>
      <div class="stat">
        <div class="stat__label">运行时长</div>
        <div class="stat__value">{{ uptime }}</div>
        <div class="stat__hint">内核 {{ state.host.kernel }}</div>
      </div>
      <div class="stat">
        <div class="stat__label">执行权限</div>
        <div class="stat__value">
          <span :class="canSchedule ? 'badge badge--ok' : 'badge badge--warn'">
            {{ canSchedule ? '可调度' : '受限' }}
          </span>
        </div>
        <div class="stat__hint">
          {{ state.permission.reason || (state.permission.root ? 'root' : '非 root') }}
        </div>
      </div>
    </div>
  </section>
</template>
