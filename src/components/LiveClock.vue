<script setup lang="ts">
import { computed } from 'vue'
import { useNow } from '../composables/useNow'

const props = withDefaults(
  defineProps<{
    label?: string
  }>(),
  {
    label: '',
  },
)

const { now } = useNow()
const currentDate = computed(() => new Date(now.value * 1000))
const timeText = computed(() =>
  currentDate.value.toLocaleTimeString('zh-CN', { hour12: false }),
)

const dateText = computed(() => {
  const year = currentDate.value.getFullYear()
  const month = String(currentDate.value.getMonth() + 1).padStart(2, '0')
  const day = String(currentDate.value.getDate()).padStart(2, '0')

  return `${year}-${month}-${day}`
})

const dateTime = computed(() => currentDate.value.toISOString())
</script>

<template>
  <div class="live-clock">
    <span v-if="props.label" class="live-clock__label">{{ props.label }}</span>
    <time class="live-clock__time" :datetime="dateTime">{{ timeText }}</time>
    <time class="live-clock__date" :datetime="dateText">{{ dateText }}</time>
  </div>
</template>

<style scoped>
.live-clock {
  display: inline-grid;
  gap: 4px;
  min-width: 0;
  justify-items: start;
  font-variant-numeric: tabular-nums;
}

.live-clock__label {
  color: var(--site-muted);
  font-size: 12px;
  font-weight: 600;
}

.live-clock__time {
  font-family: ui-monospace, 'SF Mono', Menlo, Consolas, monospace;
  font-size: clamp(28px, 5vw, 46px);
  font-weight: 700;
  line-height: 1;
  letter-spacing: 0.04em;
}

.live-clock__date {
  color: var(--site-muted);
  font-size: 13px;
}
</style>