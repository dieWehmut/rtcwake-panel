<script setup lang="ts">
import { computed } from 'vue'
import { formatClock, formatDateTime, type RtcInfo } from '../api'

const props = defineProps<{
  rtc: RtcInfo
  now: number
}>()

const alarmActive = computed(() => props.rtc.alarm_epoch !== null)
const remainingSeconds = computed(() =>
  props.rtc.alarm_epoch === null ? 0 : Math.max(0, Math.floor(props.rtc.alarm_epoch - props.now)),
)
const ringProgress = computed(() => Math.min(100, (remainingSeconds.value / 300) * 100))
const ringStyle = computed(() => ({
  background: `conic-gradient(var(--ring-color) ${ringProgress.value}%, var(--surface-strong) 0)`,
}))
</script>

<template>
  <section class="card rtc-clock" aria-labelledby="rtc-clock-title">
    <h2 id="rtc-clock-title" class="card__title">
      <span>RTC 实时状态</span>
      <span class="badge" :class="rtc.present ? 'badge--ok' : 'badge--warn'">
        <span class="dot"></span>
        {{ rtc.present ? '设备可用' : 'RTC 不可用' }}
      </span>
    </h2>

    <div class="rtc-clock__body">
      <div
        class="rtc-clock__ring"
        :class="{ 'rtc-clock__ring--warning': alarmActive && remainingSeconds < 60 }"
        :style="ringStyle"
        role="progressbar"
        aria-label="闹钟剩余时间，按 300 秒计"
        aria-valuemin="0"
        aria-valuemax="300"
        :aria-valuenow="remainingSeconds"
      >
        <div class="rtc-clock__dial">
          <strong class="rtc-clock__remaining">{{
            alarmActive ? remainingSeconds : '空闲'
          }}</strong>
          <span v-if="alarmActive" class="rtc-clock__unit">秒后唤醒</span>
          <span v-else class="rtc-clock__unit">未设置闹钟</span>
        </div>
      </div>

      <dl class="rtc-clock__details">
        <div>
          <dt>RTC 设备</dt>
          <dd class="rtc-clock__device">{{ rtc.device }}</dd>
        </div>
        <div>
          <dt>RTC 时间</dt>
          <dd>{{ formatClock(rtc.rtc_now) }}</dd>
        </div>
        <div>
          <dt>闹钟状态</dt>
          <dd>
            <span class="badge" :class="alarmActive ? 'badge--ok' : 'badge--off'">
              {{ alarmActive ? '已布防' : '空闲' }}
            </span>
          </dd>
        </div>
        <div v-if="alarmActive">
          <dt>目标时刻</dt>
          <dd>{{ formatDateTime(rtc.alarm_epoch) }}</dd>
        </div>
      </dl>
    </div>
  </section>
</template>

<style scoped>
.rtc-clock__body {
  display: grid;
  grid-template-columns: 156px minmax(0, 1fr);
  align-items: center;
  gap: 24px;
}

.rtc-clock__ring {
  --ring-color: var(--site-accent);
  display: grid;
  width: 156px;
  aspect-ratio: 1;
  padding: 9px;
  border-radius: 50%;
  place-items: center;
}

.rtc-clock__ring--warning {
  --ring-color: var(--warn);
}

.rtc-clock__dial {
  display: flex;
  width: 100%;
  height: 100%;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  border: 1px solid var(--site-border);
  border-radius: 50%;
  background: var(--site-bg);
  box-shadow: inset 0 0 24px rgb(var(--site-accent-rgb) / 0.06);
}

.rtc-clock__remaining {
  font-family: ui-monospace, 'SF Mono', Menlo, Consolas, monospace;
  font-size: 32px;
  line-height: 1.2;
  font-variant-numeric: tabular-nums;
}

.rtc-clock__unit {
  margin-top: 5px;
  color: var(--site-muted);
  font-size: 11px;
}

.rtc-clock__details {
  display: grid;
  gap: 13px;
  min-width: 0;
  margin: 0;
}

.rtc-clock__details > div {
  display: grid;
  grid-template-columns: 74px minmax(0, 1fr);
  align-items: center;
  gap: 12px;
}

.rtc-clock__details dt {
  color: var(--site-muted);
  font-size: 12px;
}

.rtc-clock__details dd {
  min-width: 0;
  margin: 0;
  font-size: 13px;
  font-variant-numeric: tabular-nums;
}

.rtc-clock__device {
  overflow-wrap: anywhere;
  font-family: ui-monospace, 'SF Mono', Menlo, Consolas, monospace;
}

@media (max-width: 520px) {
  .rtc-clock__body {
    grid-template-columns: 1fr;
  }

  .rtc-clock__ring {
    margin-inline: auto;
  }
}
</style>
