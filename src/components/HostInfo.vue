<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { PanelState } from '../api'
import { useNow } from '../composables/useNow'

const props = defineProps<{
  state: PanelState | null
}>()

const { now } = useNow()
const clockBase = ref({ host: 0, local: 0 })

watch(
  () => props.state?.host.now,
  (host) => {
    if (host !== undefined) {
      clockBase.value = { host, local: Math.floor(Date.now() / 1000) }
    }
  },
  { immediate: true },
)

const uptime = computed(() => {
  const seconds = Math.max(0, Math.floor(props.state?.host.uptime_seconds ?? 0))
  const days = Math.floor(seconds / 86400)
  const hours = Math.floor((seconds % 86400) / 3600)
  const minutes = Math.floor((seconds % 3600) / 60)
  return `${days} 天 ${hours} 小时 ${minutes} 分`
})

const hostNow = computed(() => {
  const state = props.state
  if (!state) return '--'
  const { host, local } = clockBase.value
  const epoch = host + Math.max(0, now.value - local)
  return new Intl.DateTimeFormat('zh-CN', {
    timeZone: state.host.timezone,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false,
  }).format(new Date(epoch * 1000))
})
</script>

<template>
  <section v-if="state" class="card">
    <h2 class="card__title">主机信息</h2>
    <div class="grid grid--stats">
      <div class="stat">
        <div class="stat__label">主机名</div>
        <div class="stat__value">{{ state.host.name }}</div>
        <div class="stat__hint">{{ state.host.pve_version || '非 PVE 或未知' }}</div>
      </div>
      <div class="stat">
        <div class="stat__label">内核版本</div>
        <div class="stat__value">{{ state.host.kernel }}</div>
        <div class="stat__hint">运行 {{ uptime }}</div>
      </div>
      <div class="stat">
        <div class="stat__label">时区与当前时间</div>
        <div class="stat__value">{{ state.host.timezone }}</div>
        <div class="stat__hint">{{ hostNow }}</div>
      </div>
      <div class="stat">
        <div class="stat__label">RTC 设备</div>
        <div class="stat__value">{{ state.rtc.device }}</div>
        <div class="stat__hint">
          <span class="badge" :class="state.rtc.present ? 'badge--ok' : 'badge--warn'">
            {{ state.rtc.present ? '设备可用' : 'RTC 不可用' }}
          </span>
        </div>
      </div>
      <div class="stat">
        <div class="stat__label">rtcwake 路径</div>
        <div class="stat__value">{{ state.rtcwake.path }}</div>
        <div class="stat__hint">
          <span class="badge" :class="state.rtcwake.available ? 'badge--ok' : 'badge--warn'">
            {{ state.rtcwake.available ? '命令可用' : 'rtcwake 不可用' }}
          </span>
        </div>
      </div>
      <div class="stat">
        <div class="stat__label">权限状态</div>
        <div class="stat__value">
          <span class="badge" :class="state.permission.can_schedule ? 'badge--ok' : 'badge--warn'">
            {{ state.permission.can_schedule ? '可以布防' : '无法布防' }}
          </span>
        </div>
        <div class="stat__hint">
          {{ state.permission.root ? 'root 权限' : '非 root 用户' }}
          <template v-if="state.permission.reason"> · {{ state.permission.reason }}</template>
        </div>
      </div>
    </div>
  </section>
</template>
