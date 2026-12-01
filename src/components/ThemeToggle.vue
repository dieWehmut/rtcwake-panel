<script setup lang="ts">
const props = defineProps<{
  modelValue: 'dark' | 'light'
}>()

const emit = defineEmits<{
  'update:modelValue': [value: 'dark' | 'light']
}>()

function toggleTheme() {
  emit('update:modelValue', props.modelValue === 'dark' ? 'light' : 'dark')
}
</script>

<template>
  <button
    type="button"
    class="theme-toggle"
    :aria-label="modelValue === 'dark' ? '切换为浅色主题' : '切换为深色主题'"
    @click="toggleTheme"
  >
    <svg
      v-if="modelValue === 'dark'"
      width="16"
      height="16"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      stroke-width="1.8"
      stroke-linecap="round"
      stroke-linejoin="round"
      aria-hidden="true"
    >
      <path d="M20.5 14.2A8.5 8.5 0 0 1 9.8 3.5 8.5 8.5 0 1 0 20.5 14.2Z" />
    </svg>
    <svg
      v-else
      width="16"
      height="16"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      stroke-width="1.8"
      stroke-linecap="round"
      aria-hidden="true"
    >
      <circle cx="12" cy="12" r="4" />
      <path
        d="M12 2v2M12 20v2M4.93 4.93l1.42 1.42M17.66 17.66l1.41 1.41M2 12h2M20 12h2M4.93 19.07l1.42-1.42M17.66 6.34l1.41-1.41"
      />
    </svg>
    <span>{{ modelValue === 'dark' ? '深色' : '浅色' }}</span>
  </button>
</template>
