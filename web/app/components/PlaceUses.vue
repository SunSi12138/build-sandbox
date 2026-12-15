<script setup lang="ts">
import type { CommunityRecord } from '~/types/community'
import { errorMessage } from '~/utils/format'
import { unitPaths, type PlaceUse, type UnitRecord } from '~/utils/placeUnits'

const props = defineProps<{
  pointId: string
  units?: UnitRecord[]
  useId?: string
  readonly?: boolean
  disabled?: boolean
}>()
const route = useRoute()
const panel = useTemplateRef('panel')
const uses = ref<CommunityRecord<PlaceUse>[]>([])
const current = ref<CommunityRecord<PlaceUse> | null>(null)
const error = ref('')
const loading = ref(false)
const open = ref(false)
const showEnded = ref(false)
const { purpose, loadPurposes } = usePurposeCatalog()
const paths = computed(() => unitPaths(props.units ?? []))
const ended = (item: CommunityRecord<PlaceUse>) => item.archived || item.data.state === '已结束'
const active = computed(() => uses.value.filter(item => !ended(item)))
const previous = computed(() => uses.value.filter(ended))
const shown = computed(() => showEnded.value ? previous.value : active.value)

function changeOpen(value: boolean) {
  if (!value && panel.value?.busy) return
  if (!value && panel.value?.dirty && !window.confirm('使用情况尚未保存，放弃修改吗？')) return
  open.value = value
}
function choose(record: CommunityRecord<PlaceUse> | null) {
  current.value = record
  open.value = true
}
function revealUse() {
  const found = uses.value.find(item => item.id === props.useId)
  if (found && !panel.value?.busy && !panel.value?.dirty) {
    showEnded.value = ended(found)
    choose(found)
  }
}
async function load(reveal = false) {
  const pointId = props.pointId
  loading.value = true
  error.value = ''
  try {
    const [rows] = await Promise.all([
      $fetch<CommunityRecord<PlaceUse>[]>('/api/records/use', { query: { parentId: pointId, all: true } }),
      loadPurposes(),
    ])
    if (pointId !== props.pointId) return
    uses.value = rows
    if (reveal) revealUse()
  } catch (e) {
    if (pointId === props.pointId) error.value = errorMessage(e)
  } finally {
    if (pointId === props.pointId) loading.value = false
  }
}
function saved(record: CommunityRecord<PlaceUse>) {
  open.value = false
  showEnded.value = ended(record)
  void load()
}
watch(() => props.pointId, () => {
  uses.value = []
  open.value = false
  showEnded.value = false
  void load(true)
}, { immediate: true })
watch(() => props.useId, revealUse)
</script>
<template>
  <section class="panel" data-testid="place-uses">
    <div class="panel-head">
      <h2 class="section-title">使用情况</h2>
      <UButton v-if="!readonly" label="添加使用情况" icon="i-lucide-plus" variant="link" :disabled="disabled" @click="choose(null)" />
    </div>
    <div class="panel-body">
      <div v-if="previous.length" class="flex gap-2">
        <UButton :variant="showEnded ? 'ghost' : 'soft'" :aria-pressed="!showEnded" :label="`当前使用 (${active.length})`" @click="showEnded = false" />
        <UButton :variant="showEnded ? 'soft' : 'ghost'" :aria-pressed="showEnded" :label="`历史使用 (${previous.length})`" @click="showEnded = true" />
      </div>
      <template v-if="error">
        <UAlert :description="error" color="error" />
        <UButton label="重试" variant="link" @click="load(true)" />
      </template>
      <p v-else-if="loading" class="text-muted">正在读取使用记录…</p>
      <template v-else>
        <button v-for="item in shown" :key="item.id" type="button" class="use-row" @click="choose(item)">
          <span class="text-xl">{{ purpose(item.data.purposeId)?.data.icon }}</span>
          <span class="min-w-0 flex-1 text-left break-all">
            <strong>{{ item.name }}</strong>
            <span class="block text-sm text-muted">{{ [paths.get(item.data.unitId ?? ''), item.data.position,
              purpose(item.data.purposeId)?.name, item.data.state].filter(Boolean).join(' · ') }}</span>
            <span v-if="item.data.startDate || item.data.endDate" class="block text-xs text-muted">
              {{ item.data.startDate || '开始日期未登记' }} 至 {{ item.data.endDate || (ended(item) ? '结束日期未登记' : '今') }}
            </span>
          </span>
          <UIcon name="i-lucide-chevron-right" />
        </button>
        <p v-if="!shown.length" class="text-muted">{{ showEnded ? '暂无历史使用记录' : '暂无当前使用记录' }}</p>
      </template>
    </div>
  </section>
  <USlideover :open="open" :dismissible="!panel?.busy" :close="!panel?.busy" :title="current ? '使用情况' : '添加使用情况'"
    :ui="{ content: 'w-full max-w-[500px]' }" @update:open="changeOpen">
    <template #body>
      <UseDetailPanel v-if="open" ref="panel" :point-id="pointId" :record="current" :units="units"
        :readonly="readonly" :disabled="disabled" :return-to="route.fullPath" @saved="saved" @cancel="open = false" />
    </template>
  </USlideover>
</template>
<style scoped>
.use-row { display: flex; align-items: center; gap: 12px; width: 100%; padding: 14px 0; border-bottom: 1px solid var(--border); }
</style>
