<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import FloatSettings from './components/FloatSettings.vue'
import BackgroundLayer from './components/background/BackgroundLayer.vue'
import HistoryTable from './components/HistoryTable.vue'
import HostInfo from './components/HostInfo.vue'
import LiveClock from './components/LiveClock.vue'
import LoginGate from './components/LoginGate.vue'
import PageHeading from './components/PageHeading.vue'
import PanelFooter from './components/PanelFooter.vue'
import QuickActions from './components/QuickActions.vue'
import RtcClockWidget from './components/RtcClockWidget.vue'
import ScheduleForm from './components/ScheduleForm.vue'
import ScrollSpySidebar from './components/ScrollSpySidebar.vue'
import SiteBreadcrumb from './components/SiteBreadcrumb.vue'
import SiteSidebar from './components/SiteSidebar.vue'
import StatusPanel from './components/StatusPanel.vue'
import { useNow } from './composables/useNow'
import { useDisplayModePreference } from './composables/useDisplayModePreference'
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

const SECTIONS = [
  { anchor: 'status', label: '运行状态' },
  { anchor: 'rtc', label: 'RTC 闹钟' },
  { anchor: 'quick', label: '快捷操作' },
  { anchor: 'new', label: '新建计划' },
  { anchor: 'history', label: '操作记录' },
]

const demo = isDemoMode()
const authed = ref(false)
const loading = ref(true)
const busy = ref(false)
const state = ref<PanelState | null>(null)
const toasts = ref<Toast[]>([])
const theme = ref<'dark' | 'light'>('dark')
const activeSection = ref(SECTIONS[0].anchor)
const { now } = useNow()
const { isConsole } = useDisplayModePreference()

let timer: number | undefined
let toastSeed = 0

const canSchedule = computed(() => Boolean(state.value?.permission.can_schedule))

const crumbs = computed(() => {
  const current = SECTIONS.find((item) => item.anchor === activeSection.value) || SECTIONS[0]
  return [{ label: 'Home', anchor: 'status' }, { label: 'Power', anchor: 'status' }, { label: current.label }]
})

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

  <template v-else-if="!isConsole">
    <div class="desktop-layout">
      <SiteSidebar class="desktop-layout__sidebar" :items="SECTIONS" :active="activeSection" />

      <div class="desktop-layout__content">
        <SiteBreadcrumb :crumbs="crumbs" />

      <div class="desktop-layout__result">
        <main class="desktop-layout__main">
          <PageHeading
            icon
            title="Power schedule"
            description="Schedule a Linux or Proxmox VE host to power off and wake itself through the RTC alarm. Nothing leaves the machine: the panel talks directly to rtcwake."
          >
            <template #title-extra>
              <LiveClock />
            </template>
          </PageHeading>

          <section class="panel-view">
            <div class="panel-view__main">
              <HostInfo :state="state" />

              <section id="status" class="panel-section">
                <h2 class="section-heading">运行状态</h2>
                <StatusPanel v-if="state" :state="state" />
              </section>

              <section id="rtc" class="panel-section">
                <h2 class="section-heading">RTC 闹钟</h2>
                <RtcClockWidget v-if="state" :rtc="state.rtc" :now="now" />
              </section>

              <section id="quick" class="panel-section">
                <h2 class="section-heading">快捷操作</h2>
                <QuickActions :busy="busy" :can-schedule="canSchedule" @quick="onSchedule" />
              </section>

              <section id="new" class="panel-section">
                <h2 class="section-heading">新建计划</h2>
                <ScheduleForm :disabled="!canSchedule" :busy="busy" @schedule="onSchedule" />

                <div class="feed-entry-card">
                  <div class="feed-entry-card__body">
                    <h2>删除现有计划</h2>
                    <p class="feed-entry-card__description">
                      清除 RTC 闹钟，同时取消待执行的定点关机任务。
                    </p>
                    <div class="actions">
                      <button
                        class="btn btn--danger"
                        type="button"
                        :disabled="busy || (!state?.rtc.alarm_epoch && !state?.pending_window)"
                        @click="onCancel"
                      >
                        清除唤醒计划
                      </button>
                    </div>
                  </div>
                </div>
              </section>

              <section id="history" class="panel-section">
                <h2 class="section-heading">操作记录</h2>
                <HistoryTable v-if="state" :items="state.history" />
              </section>
            </div>
          </section>

          <PanelFooter :uptime-seconds="state?.host.uptime_seconds ?? 0" />
        </main>
      </div>
      </div>

      <ScrollSpySidebar :items="SECTIONS" @update:active="activeSection = $event" />
      <FloatSettings v-model="theme" />
      <BackgroundLayer />
    </div>
  </template>

  <template v-else>
    <div class="desktop-layout desktop-layout--console">
      <div class="desktop-layout__content">
        <main class="desktop-layout__main">
          <PageHeading title="Nexus Console" description="Type /mode/classic or use the display-mode control to return to the standard layout." />
          <section class="panel-section">
            <StatusPanel v-if="state" :state="state" />
          </section>
        </main>
        <PanelFooter :uptime-seconds="state?.host.uptime_seconds ?? 0" />
      </div>
      <FloatSettings v-model="theme" />
      <BackgroundLayer />
    </div>
  </template>

  <div class="toast-layer">
    <div v-for="toast in toasts" :key="toast.id" class="toast" :class="`toast--${toast.kind}`">
      {{ toast.text }}
    </div>
  </div>
</template>