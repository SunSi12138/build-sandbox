<script setup lang="ts">
defineProps<{ title: string; description?: string; eyebrow?: string; back?: string; centered?: boolean }>()
</script>
<template>
  <header class="page-header" :class="{ 'detail-header': centered }">
    <div class="page-title-wrap" :class="{ 'has-back': back }">
      <UButton v-if="back" :to="back" icon="i-lucide-chevron-left" color="neutral" variant="link" class="page-back" aria-label="返回"><span class="page-back-label">返回</span></UButton>
      <h1 :title="title">{{ title }}</h1><slot name="badge" />
    </div>
    <div v-if="$slots.actions || $slots.default" class="page-actions"><slot name="actions"><slot /></slot></div>
  </header>
</template>
<style scoped>
/* Keep equal space on each side for Back and up to two icon actions. */
.detail-header {
  display: grid;
  grid-template-columns: minmax(80px, 1fr) minmax(0, auto) minmax(80px, 1fr);
}
.detail-header .page-title-wrap { display: contents; }
.detail-header .page-back { grid-column: 1; position: static; justify-self: start; }
.detail-header h1 { grid-column: 2; text-align: center; }
.detail-header .page-actions { grid-column: 3; justify-self: end; }
</style>
