<script setup lang="ts">
import type { MapFeature } from '~/types/community'
import { downloadWord } from '~/utils/wordDownload'
import { errorMessage } from '~/utils/format'

const props = defineProps<{ places: MapFeature[] }>()
const emit = defineEmits<{ refresh: [] }>()
const toast = useToast()
const busy = ref(false)
const gridOpen = ref(false)
const gridId = ref('')
const snapshot = shallowRef<MapFeature[]>([])
const changes = computed(() => snapshot.value.filter(item => item.communityId !== gridId.value))
const missingRevision = computed(() => changes.value.some(item => !Number.isInteger(item.pointRevision)))
const canMove = computed(() => gridId.value && changes.value.length > 0 && changes.value.length <= 100 && !missingRevision.value)
const planSelection = useState<string[]>('community-map-plan-selection', () => [])

async function arrange() {
  if (!props.places.length) return
  planSelection.value = props.places.map(item => item.id)
  await navigateTo({ path: '/plans', query: { from: 'map' } })
}

async function exportPlaces() {
  if (busy.value || !props.places.length || props.places.length > 200) return
  busy.value = true
  try {
    const ids = props.places.map(item => encodeURIComponent(item.id)).join(',')
    await downloadWord(`/api/reports/places/xlsx?ids=${ids}&temporary=all`, '地图选区场所台账.xlsx')
  } catch (e) {
    toast.add({ title: '导出场所台账失败', description: errorMessage(e), color: 'error' })
  } finally { busy.value = false }
}

function chooseGrid() {
  // A background refresh must not add places to a confirmation already open.
  snapshot.value = [...props.places]
  gridId.value = ''
  gridOpen.value = true
}

async function move() {
  if (busy.value || !canMove.value) return
  const items = changes.value.map(item => ({ id: item.id, revision: item.pointRevision }))
  busy.value = true
  try {
    await $fetch('/api/points/batch-grid', { method: 'POST', body: { communityId: gridId.value, items }, retry: 0 })
    toast.add({ title: `已调整 ${items.length} 处场所的网格`, color: 'success' })
  } catch (e) {
    toast.add({ title: '调整网格失败', description: errorMessage(e), color: 'error' })
  } finally {
    gridOpen.value = false
    busy.value = false
    emit('refresh')
  }
}
</script>

<template>
  <div class="flex flex-wrap gap-2">
    <UButton label="安排检查" size="sm" :disabled="busy" @click="arrange" />
    <UButton label="调整网格" size="sm" variant="outline" :disabled="busy" @click="chooseGrid" />
    <UButton label="导出台账" size="sm" color="neutral" variant="outline" :disabled="busy || places.length>200" @click="exportPlaces" />
    <p v-if="places.length>200" class="text-xs text-muted">导出台账每次最多 200 处，请缩小选区或分批导出。</p>
    <UModal v-model:open="gridOpen" title="批量调整网格" :dismissible="!busy" :close="!busy">
      <template #body>
        <div class="space-y-3">
          <UFormField label="目标网格"><GridTreeSelect v-model="gridId" :disabled="busy" placeholder="选择目标网格" /></UFormField>
          <p>已选 {{ snapshot.length }} 处，{{ gridId ? '将调整 ' + changes.length + ' 处，已在目标网格的场所会跳过。' : '每次最多调整 100 处。' }}</p>
          <UAlert v-if="changes.length>100" color="warning" description="待调整场所超过 100 处，请缩小选区或分批处理。" />
          <UAlert v-else-if="missingRevision" color="warning" description="场所版本信息缺失，请刷新地图后重试。" />
          <ul class="max-h-52 overflow-auto divide-y divide-default">
            <li v-for="item in changes" :key="item.id" class="py-2 text-sm">
              {{ item.name }} <span class="text-muted">{{ item.address }}</span>
            </li>
          </ul>
        </div>
      </template>
      <template #footer>
        <UButton label="取消" color="neutral" variant="outline" :disabled="busy" @click="gridOpen=false" />
        <UButton label="确认调整" :disabled="!canMove || busy" :loading="busy" @click="move" />
      </template>
    </UModal>
  </div>
</template>
