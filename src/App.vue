<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import HistoryTable from './components/HistoryTable.vue'
import HostInfo from './components/HostInfo.vue'
import LoginGate from './components/LoginGate.vue'
import QuickActions from './components/QuickActions.vue'
import RtcClockWidget from './components/RtcClockWidget.vue'
import ScheduleForm from './components/ScheduleForm.vue'
import StatusPanel from './components/StatusPanel.vue'
import ThemeToggle from './components/ThemeToggle.vue'
import { useNow } from './composables/useNow'
import {
  cancel,
  fetchState,
  logout,
  schedule,
  RequestError,
  type PanelState,
  type ScheduleRequest,
} from './api'

type Toast = { id: number; text: string; kind: 'ok' | 'error' }

const authed = ref(false)
const loading = ref(true)
const busy = ref(false)
const state = ref<PanelState | null>(null)
const toasts = ref<Toast[]>([])
const theme = ref<'dark' | 'light'>('dark')
const { now } = useNow()

let timer: number | undefined
let toastSeed = 0

const canSchedule = computed(() => Boolean(state.value?.permission.can_schedule))

function pushToast(text: string, kind: 'ok' | 'error' = 'ok') {
  const id = ++toastSeed
  toasts.value = [...toasts.value, { id, text, kind }]
  window.setTimeout(() => {
    toasts.value = toasts.value.filter((item) => item.id !== id)
  }, 4200)
}

function applyTheme(next: 'dark' | 'light') {
  document.documentElement.setAttribute('data-theme', next)
  document.documentElement.style.colorScheme = next
  try {
    localStorage.setItem('rtw-theme', next)
  } catch (error) {
    /* 隐私模式下写入失败不影响使用 */
  }
}

watch(theme, (next) => applyTheme(next), { immediate: false })

async function refresh() {
  try {
    state.value = await fetchState()
    authed.value = true
  } catch (error) {
    if (error instanceof RequestError && error.status === 401) {
      authed.value = false
      state.value = null
    } else {
      pushToast('无法读取面板状态', 'error')
    }
  } finally {
    loading.value = false
  }
}

async function onSchedule(payload: ScheduleRequest) {
  if (busy.value) return
  busy.value = true
  try {
    const result = await schedule(payload)
    pushToast(result.message)
    if (payload.action === 'off') {
      pushToast('机器即将关机，页面断开属于正常现象', 'ok')
      stopPolling()
      return
    }
    await refresh()
  } catch (error) {
    if (error instanceof RequestError) {
      pushToast(error.message, 'error')
    } else {
      pushToast('请求失败', 'error')
    }
  } finally {
    busy.value = false
  }
}

async function onCancel() {
  if (busy.value) return
  busy.value = true
  try {
    const result = await cancel()
    pushToast(result.message)
    await refresh()
  } catch (error) {
    pushToast(error instanceof RequestError ? error.message : '取消失败', 'error')
  } finally {
    busy.value = false
  }
}

async function onLogout() {
  try {
    await logout()
  } catch (error) {
    /* 忽略登出请求失败，前端仍然回到登录页 */
  }
  authed.value = false
  state.value = null
  stopPolling()
}

function startPolling() {
  stopPolling()
  timer = window.setInterval(() => {
    if (!busy.value) void refresh()
  }, 5000)
}

function stopPolling() {
  if (timer !== undefined) {
    window.clearInterval(timer)
    timer = undefined
  }
}

function onAuthed() {
  void refresh().then(startPolling)
}

onMounted(() => {
  let saved: string | null = null
  try {
    saved = localStorage.getItem('rtw-theme')
  } catch (error) {
    saved = null
  }
  if (!saved) saved = document.documentElement.getAttribute('data-theme')
  theme.value = saved === 'light' ? 'light' : 'dark'
  applyTheme(theme.value)
  void refresh().then(() => {
    if (authed.value) startPolling()
  })
})

onBeforeUnmount(stopPolling)
</script>

<template>
  <LoginGate v-if="!loading && !authed" @authed="onAuthed" />

  <div v-else-if="loading" class="login"><p class="muted">正在连接面板…</p></div>

  <div v-else class="shell">
    <aside class="sidebar">
      <div>
        <div class="brand">
          <span class="brand__mark"></span>
          <span class="brand__name">rtcwake</span>
        </div>
        <div class="brand__sub" style="margin-top: 4px">power schedule</div>
      </div>

      <nav class="nav">
        <a class="nav__item is-active" href="#status">运行状态</a>
        <a class="nav__item" href="#rtc">RTC 闹钟</a>
        <a class="nav__item" href="#new">新建计划</a>
        <a class="nav__item" href="#history">操作记录</a>
      </nav>

      <div class="sidebar__foot">
        <ThemeToggle v-model="theme" />
        <button class="theme-toggle" type="button" @click="onLogout">退出登录</button>
        <span>{{ state?.host.name }}</span>
      </div>
    </aside>

    <main class="content">
      <header class="page-head">
        <div>
          <h1 class="page-title">定时开机</h1>
          <p class="page-sub">通过 RTC 闹钟让主机在指定时间自动上电</p>
        </div>
        <div class="clock">
          <div class="clock__time">
            {{ new Date(now * 1000).toLocaleTimeString('zh-CN', { hour12: false }) }}
          </div>
          <div class="clock__date">{{ new Date(now * 1000).toLocaleDateString('zh-CN') }}</div>
        </div>
      </header>

      <div class="stack">
        <HostInfo :state="state" />

        <div id="status">
          <StatusPanel v-if="state" :state="state" />
        </div>

        <div id="rtc">
          <RtcClockWidget v-if="state" :rtc="state.rtc" :now="now" />
        </div>

        <QuickActions :busy="busy" :can-schedule="canSchedule" @quick="onSchedule" />

        <div id="new">
          <ScheduleForm :disabled="!canSchedule" :busy="busy" @schedule="onSchedule" />
        </div>

        <section class="card">
          <h2 class="card__title"><span>取消闹钟</span></h2>
          <p class="muted" style="margin: 0 0 14px; font-size: 13px">
            清除 RTC 里已写入的唤醒时间，机器将不会自动上电。
          </p>
          <button
            class="btn btn--danger"
            type="button"
            :disabled="busy || !state?.rtc.alarm_epoch"
            @click="onCancel"
          >
            清除唤醒闹钟
          </button>
        </section>

        <div id="history">
          <HistoryTable v-if="state" :items="state.history" />
        </div>
      </div>
    </main>
  </div>

  <div class="toast-layer">
    <div v-for="toast in toasts" :key="toast.id" class="toast" :class="`toast--${toast.kind}`">
      {{ toast.text }}
    </div>
  </div>
</template>