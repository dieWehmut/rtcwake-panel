<script setup lang="ts">
import { ref } from 'vue'
import { login, RequestError } from '../api'

const emit = defineEmits<{ (event: 'authed'): void }>()

const token = ref('')
const busy = ref(false)
const error = ref('')

async function submit() {
  if (!token.value.trim() || busy.value) return
  busy.value = true
  error.value = ''
  try {
    await login(token.value.trim())
    emit('authed')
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
