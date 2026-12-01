<template>
  <nav class="route-breadcrumb" aria-label="Current page path">
    <template v-for="(crumb, index) in crumbs" :key="`${crumb.label}:${index}`">
      <span v-if="index > 0" class="route-breadcrumb__separator" aria-hidden="true">&gt;</span>
      <a
        v-if="crumb.anchor && index < crumbs.length - 1"
        class="route-breadcrumb__item"
        :href="'#' + crumb.anchor"
      >
        {{ crumb.label }}
      </a>
      <span
        v-else-if="index === crumbs.length - 1"
        class="route-breadcrumb__item route-breadcrumb__item--current"
        aria-current="page"
      >
        {{ crumb.label }}
      </span>
      <span v-else class="route-breadcrumb__item">
        {{ crumb.label }}
      </span>
    </template>
  </nav>
</template>

<script setup lang="ts">
type Crumb = {
  label: string
  anchor?: string
}

defineProps<{
  crumbs: Crumb[]
}>()
</script>

<style scoped>
.route-breadcrumb {
  position: fixed;
  top: 0;
  left: var(--site-sidebar-width);
  right: auto;
  z-index: 40;
  display: flex;
  align-items: center;
  gap: 3px;
  width: max-content;
  max-width: calc(100vw - var(--site-sidebar-width) - 24px);
  height: var(--site-route-path-height);
  min-width: 0;
  padding: 1px 12px 0;
  border-bottom: 1px solid transparent;
  background: transparent;
  color: var(--site-muted);
  font-size: 13px;
  font-weight: 760;
  pointer-events: none;
  animation: routePathSlide 220ms cubic-bezier(0.2, 0.9, 0.2, 1) both;
  /* The crumb is fixed, so collapsing the sidebar would snap it left while the
     column it belongs to glides. Ride the layout's own swap timing instead. */
  transition:
    left var(--sidebar-swap-duration, 340ms) var(--sidebar-swap-ease, ease),
    max-width var(--sidebar-swap-duration, 340ms) var(--sidebar-swap-ease, ease);
}

@media (prefers-reduced-motion: reduce) {
  .route-breadcrumb {
    transition: none;
  }
}

.route-breadcrumb__item {
  display: inline-flex;
  align-items: center;
  min-width: 0;
  min-height: 26px;
  padding: 0 4px;
  border-radius: 8px;
  color: inherit;
  text-decoration: none;
  pointer-events: auto;
  text-shadow: 0 1px 2px var(--site-bg), 0 0 10px var(--site-bg);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  transition:
    color 160ms ease,
    background-color 160ms ease;
}

.route-breadcrumb__item:hover,
.route-breadcrumb__item:focus-visible {
  background: color-mix(in srgb, var(--site-accent) 10%, transparent);
  color: var(--site-accent);
  text-decoration: none;
  outline: none;
}

.route-breadcrumb__item--current {
  color: var(--site-text);
}

.route-breadcrumb__item--section {
  border: 0;
  background: transparent;
  font: inherit;
  color: var(--site-accent);
  cursor: pointer;
}

.route-breadcrumb__separator {
  flex: 0 0 auto;
  color: var(--site-accent);
  font-weight: 900;
}

@media (min-width: 901px) and (max-width: 1080px) {
  .route-breadcrumb {
    right: 16px;
  }
}

@media (max-width: 900px) {
  .route-breadcrumb {
    position: sticky;
    top: var(--site-mobile-header-height);
    right: auto;
    left: auto;
    z-index: 29;
    width: 100%;
    padding-inline: 18px;
  }
}

@keyframes routePathSlide {
  from {
    opacity: 0;
    transform: translateY(-8px);
  }

  to {
    opacity: 1;
    transform: translateY(0);
  }
}
</style>
