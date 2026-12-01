<script setup lang="ts">
import { computed, ref } from 'vue'
import type { ScheduleRequest } from '../api'

const props = defineProps<{ disabled: boolean; busy: boolean }>()
const emit = defineEmits<{ (event: 'schedule', payload: ScheduleRequest): void }>()

type Mode = 'delay' | 'at' | 'window'

const mode = ref<Mode>('delay')
const minutes = ref(5)
const atValue = ref('')
function toLocalInput(date: Date): string {
  const pad = (value: number) => String(value).padStart(2, '0')
  return (
    date.getFullYear() +
    '-' + pad(date.getMonth() + 1) +
    '-' + pad(date.getDate()) +
    'T' + pad(date.getHours()) +
    ':' + pad(date.getMinutes())
  )
}

function defaultWindow() {
  const now = new Date()
  const off = new Date(now.getTime())
  off.setHours(23, 30, 0, 0)
  if (off.getTime() <= now.getTime()) off.setDate(off.getDate() + 1)
  const wake = new Date(off.getTime())
  wake.setDate(wake.getDate() + 1)
  wake.setHours(11, 0, 0, 0)
  return { off: toLocalInput(off), wake: toLocalInput(wake) }
}

const defaultTimes = defaultWindow()
const offValue = ref(defaultTimes.off)
const wakeValue = ref(defaultTimes.wake)
const preset = ref<number | null>(5)
const confirming = ref(false)

const presets = [5, 15, 30, 60, 180]

const seconds = computed(() => Math.round(minutes.value * 60))
const canSubmit = computed(() => {
  if (props.disabled || props.busy) return false
  if (mode.value === 'delay') return seconds.value >= 60 && seconds.value <= 2592000
  if (mode.value === 'window') {
    if (!offValue.value || !wakeValue.value) return false
    const off = new Date(offValue.value).getTime()
    const wake = new Date(wakeValue.value).getTime()
    return Number.isFinite(off) && Number.isFinite(wake) && wake - off >= 60000
  }
  return Boolean(atValue.value)
})

function choosePreset(value: number) {
  preset.value = value
  minutes.value = value
  mode.value = 'delay'
}

function onMinutesInput() {
  preset.value = presets.includes(minutes.value) ? minutes.value : null
}

function buildPayload(action: 'off' | 'no'): ScheduleRequest | null {
  if (mode.value === 'delay') {
    if (!canSubmit.value) return null
    return { mode: 'delay', seconds: seconds.value, action }
  }
  if (mode.value === 'window') {
    if (!canSubmit.value) return null
    const off = Math.floor(new Date(offValue.value).getTime() / 1000)
    const wake = Math.floor(new Date(wakeValue.value).getTime() / 1000)
    if (!Number.isFinite(off) || !Number.isFinite(wake)) return null
    return { mode: 'window', off_at: off, wake_at: wake }
  }
  if (!atValue.value) return null
  const epoch = Math.floor(new Date(atValue.value).getTime() / 1000)
  if (!Number.isFinite(epoch)) return null
  return { mode: 'at', at: epoch, action }
}

function armOnly() {
  const payload = buildPayload('no')
  if (payload) emit('schedule', payload)
}

function askShutdown() {
  if (!canSubmit.value) return
  confirming.value = true
}

function confirmShutdown() {
  const payload = buildPayload('off')
  confirming.value = false
  if (payload) emit('schedule', payload)
}
</script>

<template>
  <section class="card">
    <h2 class="card__title"><span>新建唤醒计划</span></h2>

    <div class="chips" style="margin-bottom: 18px">
      <button
        v-for="item in presets"
        :key="item"
        class="chip"
        :class="{ 'is-active': mode === 'delay' && preset === item }"
        type="button"
        @click="choosePreset(item)"
      >
        {{ item >= 60 ? `${item / 60} 小时` : `${item} 分钟` }}
      </button>
    </div>

    <div class="row" style="margin-bottom: 14px">
      <label class="field">
        <span class="field__label">唤醒方式</span>
        <select v-model="mode" class="select">
          <option value="delay">延时（从现在算起）</option>
          <option value="at">指定时刻</option>
          <option value="window">定点关机 + 定点开机</option>
        </select>
      </label>

      <label v-if="mode === 'delay'" class="field">
        <span class="field__label">延时（分钟）</span>
        <input
          v-model.number="minutes"
          class="input"
          type="number"
          min="1"
          max="43200"
          step="1"
          @input="onMinutesInput"
        />
      </label>

      <label v-else-if="mode === 'at'" class="field">
        <span class="field__label">开机时刻</span>
        <input v-model="atValue" class="input" type="datetime-local" />
      </label>

      <template v-else>
        <label class="field">
          <span class="field__label">关机时刻</span>
          <input v-model="offValue" class="input" type="datetime-local" />
        </label>
        <label class="field">
          <span class="field__label">开机时刻</span>
          <input v-model="wakeValue" class="input" type="datetime-local" />
        </label>
      </template>
    </div>

    <p class="muted" style="margin: 0 0 18px; font-size: 12px">
      <template v-if="mode === 'delay'">
        将在 {{ seconds }} 秒后写入 RTC 闹钟，命令等价于
        <code>rtcwake -m off -s {{ seconds }}</code>
      </template>
      <template v-else-if="mode === 'at'">
        将在指定时刻写入 RTC 闹钟，命令等价于 <code>rtcwake -m off -t &lt;epoch&gt;</code>
      </template>
      <template v-else>
        先布防 RTC 闹钟 <code>rtcwake -m no -t &lt;wake&gt;</code>，再安排
        <code>systemd-run</code> 在关机时刻执行关机。机器会先保持运行，到点关机，再在开机时刻自动上电。
      </template>
    </p>

    <div class="actions">
      <button class="btn btn--primary" type="button" :disabled="!canSubmit" @click="askShutdown">
        {{ mode === 'window' ? '安排关机与开机' : '关机并定时唤醒' }}
      </button>
      <button
        v-if="mode !== 'window'"
        class="btn"
        type="button"
        :disabled="!canSubmit"
        @click="armOnly"
      >
        仅设置闹钟
      </button>
    </div>

    <div v-if="confirming" class="card" style="margin-top: 16px; border-color: var(--site-accent)">
      <p style="margin: 0 0 14px">
        <template v-if="mode === 'window'">
          确认安排计划？机器将在 <strong>{{ offValue.replace('T', ' ') }}</strong> 关机，
          并在 <strong>{{ wakeValue.replace('T', ' ') }}</strong> 自动开机。
        </template>
        <template v-else>
          确认现在关机？机器会在
          <strong>{{ mode === 'delay' ? `${minutes} 分钟后` : atValue }}</strong>
          自动开机。关机后本页面会断开，属于正常现象。
        </template>
      </p>
      <div class="actions" style="max-width: 420px">
        <button class="btn btn--primary" type="button" @click="confirmShutdown">确认关机</button>
        <button class="btn" type="button" @click="confirming = false">取消</button>
      </div>
    </div>
  </section>
</template>
