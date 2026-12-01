<script setup lang="ts">
import { formatDateTime, type HistoryEntry } from '../api'

defineProps<{ items: HistoryEntry[] }>()

function actionLabel(entry: HistoryEntry): string {
  if (entry.mode === 'window') return '定点'
  return entry.action === 'off' ? '关机' : '仅布防'
}

function statusLabel(entry: HistoryEntry): string {
  if (entry.status === 'armed') return '已布防'
  if (entry.status === 'cancelled') return '已取消'
  if (entry.status === 'failed') return '失败'
  return entry.status
}

function statusClass(entry: HistoryEntry): string {
  if (entry.status === 'armed') return 'badge badge--ok'
  if (entry.status === 'failed') return 'badge badge--warn'
  return 'badge badge--off'
}
</script>

<template>
  <section class="card">
    <h2 class="card__title">
      <span>操作记录</span><span class="muted" style="font-size: 11px">{{ items.length }} 条</span>
    </h2>

    <div v-if="!items.length" class="empty">还没有任何操作记录</div>

    <div v-else class="history">
      <div class="history__row history__row--head">
        <span>创建时间</span>
        <span>目标</span>
        <span>唤醒时刻</span>
        <span>状态</span>
      </div>
      <div v-for="entry in items" :key="entry.id" class="history__row">
        <span class="history__mono">{{ formatDateTime(entry.created_at) }}</span>
        <span>
          <span class="badge badge--off" style="margin-right: 8px">{{ actionLabel(entry) }}</span>
          <span class="history__mono muted">{{ entry.detail }}</span>
        </span>
        <span class="history__mono">{{ formatDateTime(entry.target_epoch) }}</span>
        <span :class="statusClass(entry)">{{ statusLabel(entry) }}</span>
      </div>
    </div>
  </section>
</template>
