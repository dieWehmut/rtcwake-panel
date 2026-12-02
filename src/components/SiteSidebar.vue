<script setup lang="ts">
import { ref } from 'vue'

defineProps<{
  active: string
  items: Array<{ anchor: string; label: string }>
}>()

const avatarUrl = ref(new URL('../assets/avatar.png', import.meta.url).href)

function useAvatarFallback() {
  avatarUrl.value = '/favicon.svg'
}
</script>

<template>
  <aside class="site-sidebar" aria-label="Site sidebar">
    <a class="site-sidebar__avatar-link" href="#status">
      <img class="site-sidebar__avatar" :src="avatarUrl" alt="Avatar" @error="useAvatarFallback" />
    </a>

    <div class="site-sidebar__identity">
      <div class="site-sidebar__title">rtcwake panel</div>
    </div>

    <nav class="nav-menu" aria-label="Primary navigation">
      <a
        v-for="item in items"
        :key="item.anchor"
        class="nav-menu__item"
        :class="{ 'router-link-exact-active': item.anchor === active }"
        :href="'#' + item.anchor"
      >
        <svg
          v-if="item.anchor === 'status'"
          class="nav-menu__icon"
          viewBox="0 0 24 24"
          width="18"
          height="18"
          fill="none"
          stroke="currentColor"
          stroke-width="1.8"
          stroke-linecap="round"
          stroke-linejoin="round"
          aria-hidden="true"
        >
          <path d="m3 11 9-8 9 8" />
          <path d="M5 10v10h14V10" />
          <path d="M9 20v-6h6v6" />
        </svg>
        <svg
          v-else-if="item.anchor === 'rtc'"
          class="nav-menu__icon"
          viewBox="0 0 24 24"
          width="18"
          height="18"
          fill="none"
          stroke="currentColor"
          stroke-width="1.8"
          stroke-linecap="round"
          stroke-linejoin="round"
          aria-hidden="true"
        >
          <circle cx="12" cy="12" r="9" />
          <path d="M12 7v5l3 2" />
        </svg>
        <svg
          v-else-if="item.anchor === 'quick'"
          class="nav-menu__icon"
          viewBox="0 0 24 24"
          width="18"
          height="18"
          fill="none"
          stroke="currentColor"
          stroke-width="1.8"
          stroke-linecap="round"
          stroke-linejoin="round"
          aria-hidden="true"
        >
          <path d="m13 2-9 12h7l-1 8 10-13h-7l1-7Z" />
        </svg>
        <svg
          v-else-if="item.anchor === 'new'"
          class="nav-menu__icon"
          viewBox="0 0 24 24"
          width="18"
          height="18"
          fill="none"
          stroke="currentColor"
          stroke-width="1.8"
          stroke-linecap="round"
          stroke-linejoin="round"
          aria-hidden="true"
        >
          <rect x="3" y="5" width="18" height="16" rx="2" />
          <path d="M16 3v4M8 3v4M3 10h18" />
        </svg>
        <svg
          v-else
          class="nav-menu__icon"
          viewBox="0 0 24 24"
          width="18"
          height="18"
          fill="none"
          stroke="currentColor"
          stroke-width="1.8"
          stroke-linecap="round"
          stroke-linejoin="round"
          aria-hidden="true"
        >
          <path d="M8 6h13M8 12h13M8 18h13" />
          <path d="M3 6h.01M3 12h.01M3 18h.01" />
        </svg>
        <span>{{ item.label }}</span>
      </a>
    </nav>

    <a
      class="nav-menu__item nav-menu__item--bottom"
      href="https://github.com/dieWehmut/rtcwake-panel"
      target="_blank"
      rel="noopener noreferrer"
      title="rtcwake-panel on GitHub"
      aria-label="rtcwake-panel on GitHub"
    >
      <svg class="nav-menu__icon" viewBox="0 0 24 24" width="18" height="18" fill="currentColor" aria-hidden="true">
        <path d="M12 .8a11.4 11.4 0 0 0-3.6 22.2c.6.1.8-.2.8-.5v-2.2c-3.3.7-4-1.4-4-1.4-.5-1.4-1.3-1.8-1.3-1.8-1.1-.7.1-.7.1-.7 1.2.1 1.8 1.2 1.8 1.2 1 1.8 2.8 1.3 3.5 1 .1-.8.4-1.3.7-1.6-2.7-.3-5.5-1.3-5.5-5.9 0-1.3.5-2.4 1.2-3.2-.1-.3-.5-1.5.1-3.2 0 0 1-.3 3.3 1.2a11.4 11.4 0 0 1 6 0c2.3-1.5 3.3-1.2 3.3-1.2.6 1.7.2 2.9.1 3.2.8.8 1.2 1.9 1.2 3.2 0 4.6-2.8 5.6-5.5 5.9.4.4.8 1.1.8 2.2v3.3c0 .3.2.6.8.5A11.4 11.4 0 0 0 12 .8Z" />
      </svg>
      <span>rtcwake-panel</span>
    </a>

    <div class="site-sidebar__foot">
      <slot />
    </div>
  </aside>
</template>

<style scoped>
.site-sidebar {
  display: flex;
  flex-direction: column;
  width: var(--site-sidebar-panel-width);
  min-height: 100vh;
  padding: 16px 18px 24px;
  isolation: isolate;
  color: var(--site-text);
  border-right: 1px solid var(--site-border);
  background:
    var(--site-mesh-line-row),
    var(--site-mesh-line-column),
    var(--site-mesh-glow),
    var(--site-sidebar-bg);
  background-size: var(--site-mesh-background-size);
  box-shadow:
    12px 0 42px rgba(0, 0, 0, 0.18),
    inset -1px 0 0 color-mix(in srgb, var(--site-text) 6%, transparent);
  backdrop-filter: blur(16px) saturate(150%);
  overflow: hidden;
}

:root[data-theme="light"] .site-sidebar {
  box-shadow: inset -1px 0 0 color-mix(in srgb, var(--site-text) 8%, transparent);
}

:root[data-theme="light"] .site-sidebar::before {
  display: none;
}

.site-sidebar::before {
  position: absolute;
  inset: 0 auto 0 -42%;
  z-index: 0;
  width: 30%;
  background: linear-gradient(
    90deg,
    transparent,
    color-mix(in srgb, var(--site-accent) 14%, transparent),
    transparent
  );
  content: "";
  pointer-events: none;
  transform: skewX(-10deg);
}

.site-sidebar > * {
  position: relative;
  z-index: 1;
}

.site-sidebar__avatar-link {
  display: flex;
  justify-content: center;
  width: 152px;
  height: 152px;
  margin: 0 auto 14px;
  border-radius: 50%;
  text-decoration: none;
  cursor: pointer;
  outline: none;
}

.site-sidebar__avatar {
  width: 152px;
  height: 152px;
  border-radius: 50%;
  object-fit: cover;
  background: #fff;
  transition: transform 220ms ease;
}

.site-sidebar__avatar-link:hover .site-sidebar__avatar,
.site-sidebar__avatar-link:focus-visible .site-sidebar__avatar {
  transform: scale(1.08);
}

.site-sidebar__identity {
  text-align: center;
}

.site-sidebar__title {
  color: var(--site-text);
  font-size: 22px;
  font-weight: 800;
  line-height: 1.2;
}

@media (max-width: 900px) {
  .site-sidebar {
    width: min(56vw, 220px);
    min-height: 100%;
    padding: 26px 20px;
    border-right: 1px solid var(--site-border);
    overflow: hidden;
  }

  .site-sidebar__avatar {
    width: 128px;
    height: 128px;
  }

  .site-sidebar__avatar-link {
    width: 128px;
    height: 128px;
  }

  .site-sidebar__title {
    font-size: 20px;
  }
}

.nav-menu {
  display: flex;
  flex-direction: column;
  gap: 4px;
  align-items: stretch;
  margin-top: 10px;
  flex: 1;
}

.nav-menu__item {
  position: relative;
  overflow: hidden;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  min-height: 42px;
  padding: 0 12px;
  border-radius: 8px;
  color: var(--site-muted);
  font-size: 14px;
  font-weight: 760;
  line-height: 1.35;
  text-decoration: none;
  transition:
    color 160ms ease,
    background-color 160ms ease;
}

.nav-menu__item::after {
  position: absolute;
  inset: 0 auto 0 -44%;
  width: 32%;
  background: linear-gradient(
    90deg,
    transparent,
    color-mix(in srgb, var(--site-accent) 16%, transparent),
    transparent
  );
  content: "";
  pointer-events: none;
  transform: skewX(-10deg);
  transition: transform 260ms ease;
}

.nav-menu__item:hover,
.nav-menu__item:focus-visible,
.nav-menu__item.router-link-exact-active {
  color: var(--site-accent);
  background: color-mix(in srgb, var(--site-accent) 10%, transparent);
  text-decoration: none;
  outline: none;
}

.nav-menu__item:hover::after,
.nav-menu__item:focus-visible::after,
.nav-menu__item.router-link-exact-active::after {
  transform: translateX(430%) skewX(-10deg);
}

.nav-menu__item--bottom {
  margin-top: auto;
}

.nav-menu__icon {
  width: 18px;
  height: 18px;
  display: block;
}

@media (max-width: 900px) {
  .nav-menu {
    gap: 3px;
    margin-top: 14px;
  }

  .nav-menu__item {
    justify-content: center;
    min-height: 40px;
    padding: 0 10px;
    font-size: 14px;
  }

  .nav-menu__icon {
    width: 19px;
    height: 19px;
  }
}
</style>
