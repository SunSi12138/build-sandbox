<script setup lang="ts">
defineProps<{ label: string; icon: string; danger?: boolean; loading?: boolean }>()
defineEmits<{ click: [] }>()
</script>
<template>
  <UTooltip :text="label">
    <UButton :aria-label="label" :icon="icon" :loading="loading" :color="danger ? 'error' : 'neutral'" variant="ghost" @click="$emit('click')" />
  </UTooltip>
</template>
