<script setup lang="ts">
import type { ScheduleRequest } from '../api'

defineProps<{
  busy: boolean
  canSchedule: boolean
}>()

const emit = defineEmits<{
  quick: [request: ScheduleRequest]
}>()

const actions: Array<{ label: string; request: ScheduleRequest }> = [
  { label: '5 分钟后唤醒并关机', request: { mode: 'delay', seconds: 300, action: 'off' } },
  { label: '1 小时后唤醒并关机', request: { mode: 'delay', seconds: 3600, action: 'off' } },
  { label: '5 分钟后仅布防', request: { mode: 'delay', seconds: 300, action: 'no' } },
]
</script>

<template>
  <section>
    <p class="muted" style="margin: 0 0 10px; font-size: 12px">
      <code>rtcwake -m off -s N</code> 表示设置 N 秒后的 RTC 唤醒闹钟并关机；<code>-m no</code>
      仅布防，保持运行。
    </p>
    <div class="actions">
      <button
        v-for="item in actions"
        :key="item.label"
        class="btn btn--primary"
        type="button"
        :disabled="busy || !canSchedule"
        @click="emit('quick', item.request)"
      >
        {{ item.label }}
      </button>
    </div>
  </section>
</template>
