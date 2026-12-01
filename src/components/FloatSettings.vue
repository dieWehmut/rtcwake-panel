<template>
  <button
    class="float-settings"
    type="button"
    aria-label="切换主题"
    @click="toggleTheme"
  >
    <svg
      v-if="modelValue === 'dark'"
      xmlns="http://www.w3.org/2000/svg"
      width="20"
      height="20"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      stroke-width="1.8"
      stroke-linecap="round"
      stroke-linejoin="round"
      aria-hidden="true"
    >
      <circle cx="12" cy="12" r="4" />
      <path d="M12 2v2M12 20v2M4.93 4.93l1.42 1.42M17.66 17.66l1.41 1.41M2 12h2M20 12h2M4.93 19.07l1.42-1.42M17.66 6.34l1.41-1.41" />
    </svg>
    <svg
      v-else
      xmlns="http://www.w3.org/2000/svg"
      width="20"
      height="20"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      stroke-width="1.8"
      stroke-linecap="round"
      stroke-linejoin="round"
      aria-hidden="true"
    >
      <path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79Z" />
    </svg>
  </button>
</template>

<script setup lang="ts">
type Theme = 'dark' | 'light'

const props = defineProps<{
  modelValue: Theme
}>()

const emit = defineEmits<{
  'update:modelValue': [value: Theme]
}>()

function toggleTheme() {
  emit('update:modelValue', props.modelValue === 'dark' ? 'light' : 'dark')
}
</script>

<style scoped>
.float-settings {
  position: fixed;
  right: 26px;
  bottom: 26px;
  z-index: 60;
  width: 46px;
  height: 46px;
  padding: 0;
  border-radius: 50%;
  border: 1px solid var(--site-border);
  background: color-mix(in srgb, var(--site-sidebar-bg) 80%, transparent);
  backdrop-filter: blur(14px);
  color: var(--site-text);
  display: grid;
  place-items: center;
  box-shadow: 0 10px 30px rgba(0, 0, 0, .35);
  transition: transform .18s, border-color .18s, color .18s;
  cursor: pointer;
}

.float-settings:hover {
  transform: translateY(-2px);
  border-color: var(--site-accent);
  color: var(--site-accent);
}

@media (prefers-reduced-motion: reduce) {
  .float-settings {
    transition: none;
  }
}
</style>
