<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'

interface ScrollSpyItem {
  anchor: string
  label: string
}

const props = defineProps<{
  items: ScrollSpyItem[]
}>()

const emit = defineEmits<{
  'update:active': [anchor: string]
}>()

const active = ref(props.items[0]?.anchor ?? '')
const visibleSections = new Set<Element>()
let observer: IntersectionObserver | undefined

onMounted(() => {
  observer = new IntersectionObserver((entries) => {
    for (const entry of entries) {
      if (entry.isIntersecting) {
        visibleSections.add(entry.target)
      } else {
        visibleSections.delete(entry.target)
      }
    }

    const closest = Array.from(visibleSections).sort(
      (a, b) => Math.abs(a.getBoundingClientRect().top) - Math.abs(b.getBoundingClientRect().top),
    )[0]

    if (closest && closest.id !== active.value) {
      active.value = closest.id
      emit('update:active', active.value)
    }
  })

  for (const item of props.items) {
    const section = document.getElementById(item.anchor)
    if (section) {
      observer.observe(section)
    }
  }
})

onBeforeUnmount(() => {
  observer?.disconnect()
})
</script>

<template>
  <aside class="scroll-spy" aria-label="Page sections">
    <a
      v-for="item in items"
      :key="item.anchor"
      class="scroll-spy__item"
      :class="{ 'scroll-spy__item--active': active === item.anchor }"
      :href="'#' + item.anchor"
    >{{ item.label }}</a>
  </aside>
</template>

<style scoped>
.scroll-spy {
  position: fixed;
  right: 24px;
  top: 50%;
  transform: translateY(-50%);
  width: var(--site-scroll-spy-width, 180px);
  z-index: 30;
}

.scroll-spy__item {
  display: block;
  padding: 6px 10px;
  border-left: 2px solid var(--site-border);
  color: var(--site-muted);
  font-size: 13px;
  text-decoration: none;
  transition: color .16s, border-color .16s;
}

.scroll-spy__item--active {
  color: var(--site-accent);
  border-color: var(--site-accent);
}

@media (max-width: 1400px) {
  .scroll-spy {
    display: none;
  }
}
</style>