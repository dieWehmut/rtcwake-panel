<script setup lang="ts">
import { computed, ref } from 'vue'
import type { ScheduleRequest } from '../api'

const props = defineProps<{ disabled: boolean; busy: boolean }>()
const emit = defineEmits<{ (event: 'schedule', payload: ScheduleRequest): void }>()

type Mode = 'delay' | 'at'

const mode = ref<Mode>('delay')
const minutes = ref(5)
const atValue = ref('')
const preset = ref<number | null>(5)
const confirming = ref(false)

const presets = [5, 15, 30, 60, 180]

const seconds = computed(() => Math.round(minutes.value * 60))
const canSubmit = computed(() => {
  if (props.disabled || props.busy) return false
  if (mode.value === 'delay') return seconds.value >= 60 && seconds.value <= 2592000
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

      <label v-else class="field">
        <span class="field__label">开机时刻</span>
        <input v-model="atValue" class="input" type="datetime-local" />
      </label>
    </div>

    <p class="muted" style="margin: 0 0 18px; font-size: 12px">
      <template v-if="mode === 'delay'">
        将在 {{ seconds }} 秒后写入 RTC 闹钟，命令等价于
        <code>rtcwake -m off -s {{ seconds }}</code>
      </template>
      <template v-else>
        将在指定时刻写入 RTC 闹钟，命令等价于 <code>rtcwake -m off -t &lt;epoch&gt;</code>
      </template>
    </p>

    <div class="actions">
      <button class="btn btn--primary" type="button" :disabled="!canSubmit" @click="askShutdown">
        关机并定时唤醒
      </button>
      <button class="btn" type="button" :disabled="!canSubmit" @click="armOnly">仅设置闹钟</button>
    </div>

    <div v-if="confirming" class="card" style="margin-top: 16px; border-color: var(--site-accent)">
      <p style="margin: 0 0 14px">
        确认现在关机？机器会在
        <strong>{{ mode === 'delay' ? `${minutes} 分钟后` : atValue }}</strong>
        自动开机。关机后本页面会断开，属于正常现象。
      </p>
      <div class="actions" style="max-width: 420px">
        <button class="btn btn--primary" type="button" @click="confirmShutdown">确认关机</button>
        <button class="btn" type="button" @click="confirming = false">取消</button>
      </div>
    </div>
  </section>
</template>
