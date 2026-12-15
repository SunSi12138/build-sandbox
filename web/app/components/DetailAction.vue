<script setup lang="ts">
defineOptions({ inheritAttrs: false })
defineProps<{ label: string; icon: string; color?: 'neutral' | 'error' | 'success' }>()
</script>
<template>
  <UTooltip :text="label">
    <UButton
      v-bind="$attrs"
      :aria-label="label"
      :icon="icon"
      :color="color ?? 'neutral'"
      class="size-9 justify-center"
      variant="ghost"
    />
  </UTooltip>
</template>
