<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import HistoryTable from './components/HistoryTable.vue'
import HostInfo from './components/HostInfo.vue'
import LiveClock from './components/LiveClock.vue'
import LoginGate from './components/LoginGate.vue'
import QuickActions from './components/QuickActions.vue'
import RtcClockWidget from './components/RtcClockWidget.vue'
import ScheduleForm from './components/ScheduleForm.vue'
import StatusPanel from './components/StatusPanel.vue'
import ThemeToggle from './components/ThemeToggle.vue'
import { useNow } from './composables/useNow'
import { demoCancel, demoSchedule, demoState, isDemoMode } from './api-demo'
import {
  cancel,
  fetchState,
  login,
  logout,
  schedule,
  RequestError,
  type PanelState,
  type ScheduleRequest,
} from './api'

type Toast = { id: number; text: string; kind: 'ok' | 'error' }
type LoginPayload = { token: string; remember: boolean }

const TOKEN_KEY = 'rtw-panel-token'
const THEME_KEY = 'rtw-theme'

const demo = isDemoMode()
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

function readStorage(key: string): string | null {
  try {
    return localStorage.getItem(key)
  } catch (error) {
    return null
  }
}

function writeStorage(key: string, value: string | null) {
  try {
    if (value === null) localStorage.removeItem(key)
    else localStorage.setItem(key, value)
  } catch (error) {
    /* 隐私模式下写入失败不影响本次使用 */
  }
}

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
  writeStorage(THEME_KEY, next)
}

watch(theme, (next) => applyTheme(next))

async function refresh() {
  if (demo) {
    state.value = demoState()
    authed.value = true
    loading.value = false
    return
  }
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

async function tryRestoreSession() {
  const saved = readStorage(TOKEN_KEY)
  if (!saved) return false
  try {
    await login(saved)
    return true
  } catch (error) {
    writeStorage(TOKEN_KEY, null)
    return false
  }
}

async function onSchedule(payload: ScheduleRequest) {
  if (busy.value) return
  busy.value = true
  try {
    const result = demo ? demoSchedule(payload) : await schedule(payload)
    pushToast(result.message)
    if (payload.mode !== 'window' && payload.action === 'off') {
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
    const result = demo ? demoCancel() : await cancel()
    pushToast(result.message)
    await refresh()
  } catch (error) {
    pushToast(error instanceof RequestError ? error.message : '取消失败', 'error')
  } finally {
    busy.value = false
  }
}

async function onLogout() {
  if (!demo) {
    try {
      await logout()
    } catch (error) {
      /* 忽略登出请求失败，前端仍然回到登录页 */
    }
  }
  writeStorage(TOKEN_KEY, null)
  authed.value = false
  state.value = null
  stopPolling()
}

function startPolling() {
  stopPolling()
  if (demo) return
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

async function onAuthed(payload: LoginPayload) {
  writeStorage(TOKEN_KEY, payload.remember ? payload.token : null)
  await refresh()
  if (authed.value) startPolling()
}

async function bootstrap() {
  const savedTheme = readStorage(THEME_KEY)
  const initial = savedTheme || document.documentElement.getAttribute('data-theme')
  theme.value = initial === 'light' ? 'light' : 'dark'
  applyTheme(theme.value)

  if (demo) {
    await refresh()
    return
  }

  await refresh()
  if (authed.value) {
    startPolling()
    return
  }
  if (await tryRestoreSession()) {
    await refresh()
    if (authed.value) startPolling()
  }
}

onMounted(() => {
  void bootstrap()
})

onBeforeUnmount(stopPolling)
</script>

<template>
  <LoginGate v-if="!loading && !authed && !demo" @authed="onAuthed" />

  <div v-else-if="loading" class="login"><p class="muted">正在连接面板…</p></div>

  <div v-else class="desktop-layout">
    <aside class="site-sidebar">
      <div class="site-sidebar__avatar-link" aria-hidden="true">
        <svg class="site-sidebar__avatar" viewBox="0 0 96 96" role="img" aria-label="rtcwake panel">
          <defs>
            <linearGradient id="rtw-mark" x1="0" y1="0" x2="1" y2="1">
              <stop offset="0%" stop-color="#9b3dff" />
              <stop offset="100%" stop-color="#4a1d7a" />
            </linearGradient>
          </defs>
          <circle cx="48" cy="48" r="46" fill="url(#rtw-mark)" />
          <circle cx="48" cy="48" r="30" fill="none" stroke="rgba(255,255,255,0.85)" stroke-width="3" />
          <path d="M48 30v20l13 8" fill="none" stroke="#fff" stroke-width="4" stroke-linecap="round" />
        </svg>
      </div>

      <div class="site-sidebar__identity">
        <div class="site-sidebar__title">rtcwake</div>
        <div class="site-sidebar__sub">power schedule</div>
      </div>

      <nav class="nav-menu" aria-label="主导航">
        <a class="nav-menu__item is-active" href="#status">运行状态</a>
        <a class="nav-menu__item" href="#rtc">RTC 闹钟</a>
        <a class="nav-menu__item" href="#quick">快捷操作</a>
        <a class="nav-menu__item" href="#new">新建计划</a>
        <a class="nav-menu__item" href="#history">操作记录</a>
      </nav>

      <div class="site-sidebar__foot">
        <ThemeToggle v-model="theme" />
        <button v-if="!demo" class="nav-menu__item nav-menu__item--bare" type="button" @click="onLogout">
          退出登录
        </button>
        <span class="site-sidebar__host">{{ state?.host.name }}</span>
        <span v-if="demo" class="site-sidebar__demo">演示模式</span>
      </div>
    </aside>

    <div class="desktop-layout__content">
      <div class="route-path">
        <span>控制台</span>
        <span class="route-path__sep">/</span>
        <span class="route-path__current">定时开机</span>
      </div>

      <main class="page-surface">
        <header class="page-head">
          <div>
            <h1 class="page-title">定时开机</h1>
            <p class="page-sub">通过 RTC 闹钟让主机在指定时间自动上电</p>
          </div>
          <LiveClock class="page-clock" />
        </header>

        <div class="stack">
          <HostInfo :state="state" />

          <div id="status">
            <StatusPanel v-if="state" :state="state" />
          </div>

          <div id="rtc">
            <RtcClockWidget v-if="state" :rtc="state.rtc" :now="now" />
          </div>

          <div id="quick">
            <QuickActions :busy="busy" :can-schedule="canSchedule" @quick="onSchedule" />
          </div>

          <div id="new">
            <ScheduleForm :disabled="!canSchedule" :busy="busy" @schedule="onSchedule" />
          </div>

          <section class="card">
            <h2 class="card__title"><span>删除现有计划</span></h2>
            <p class="muted" style="margin: 0 0 14px; font-size: 13px">
              清除 RTC 闹钟，同时取消待执行的定点关机任务。
            </p>
            <button
              class="btn btn--danger"
              type="button"
              :disabled="busy || (!state?.rtc.alarm_epoch && !state?.pending_window)"
              @click="onCancel"
            >
              清除唤醒计划
            </button>
          </section>

          <div id="history">
            <HistoryTable v-if="state" :items="state.history" />
          </div>
        </div>
      </main>
    </div>
  </div>

  <div class="toast-layer">
    <div v-for="toast in toasts" :key="toast.id" class="toast" :class="`toast--${toast.kind}`">
      {{ toast.text }}
    </div>
  </div>
</template>