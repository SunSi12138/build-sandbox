<script setup lang="ts">
defineProps<{ address: string; busy: boolean }>()
defineEmits<{ qr: [address: string]; copy: [address: string] }>()
</script>

<template>
  <div class="flex items-center gap-1">
    <a :href="address" class="min-w-0 flex-1 break-all text-sm text-primary">{{ address }}</a>
    <UButton icon="i-lucide-qr-code" :aria-label="`显示 ${address} 的二维码`" title="扫码访问"
      color="neutral" variant="ghost" data-testid="listen-qr-button" :disabled="busy" @click="$emit('qr', address)" />
    <UButton label="复制" color="neutral" variant="ghost" @click="$emit('copy', address)" />
  </div>
</template>
