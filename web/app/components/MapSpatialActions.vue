<script setup lang="ts">
import type { MapFeature } from '~/types/community'

const props = defineProps<{ places: MapFeature[] }>()
const planSelection = useState<string[]>('community-map-plan-selection', () => [])

async function arrange() {
  if (!props.places.length) return
  planSelection.value = props.places.map(item => item.id)
  await navigateTo({ path: '/plans', query: { from: 'map' } })
}
</script>

<template>
  <div class="flex flex-wrap gap-2">
    <UButton label="安排检查" size="sm" @click="arrange" />
  </div>
</template>
