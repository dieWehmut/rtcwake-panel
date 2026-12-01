<script setup lang="ts">
import { ref } from 'vue'
import { login, RequestError } from '../api'

const emit = defineEmits<{
  (event: 'authed', payload: { token: string; remember: boolean }): void
}>()

const token = ref('')
const remember = ref(true)
const busy = ref(false)
const error = ref('')

async function authenticate(loginToken: string) {
  const normalizedToken = loginToken.trim()
  if (!normalizedToken || busy.value) return
  busy.value = true
  error.value = ''
  try {
    await login(normalizedToken)
    emit('authed', { token: normalizedToken, remember: remember.value })
  } catch (err) {
    if (err instanceof RequestError && err.status === 401) {
      error.value = 'Token 不正确'
    } else {
      error.value = '无法连接到面板服务'
    }
  } finally {
    busy.value = false
  }
}

async function submit() {
  await authenticate(token.value)
}

async function submitWithToken(savedToken: string) {
  token.value = savedToken.trim()
  await authenticate(token.value)
}

defineExpose({ submitWithToken })
</script>

<template>
  <div class="login">
    <form class="login__card" @submit.prevent="submit">
      <div class="brand" style="margin-bottom: 18px">
        <span class="brand__mark"></span>
        <span class="brand__name">rtcwake panel</span>
      </div>
      <h1 class="login__title">输入访问令牌</h1>
      <p class="login__hint">
        安装脚本结束时会打印这个 token，它保存在 /etc/rtcwake-panel/config.json
      </p>
      <label class="field">
        <span class="field__label">Token</span>
        <input
          v-model="token"
          class="input"
          type="password"
          autocomplete="current-password"
          autofocus
        />
      </label>
      <div style="display: flex; align-items: center; gap: 8px; margin-top: 12px; font-size: 13px">
        <input type="checkbox" id="remember-login" v-model="remember" />
        <label for="remember-login">记住登录</label>
      </div>
      <p v-if="error" class="muted" style="color: var(--danger); font-size: 13px">{{ error }}</p>
      <button
        class="btn btn--primary"
        style="width: 100%; margin-top: 18px"
        type="submit"
        :disabled="busy"
      >
        {{ busy ? '验证中' : '进入面板' }}
      </button>
    </form>
  </div>
</template>
