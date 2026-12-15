<script setup lang="ts">
import type { MapFeature } from '~/types/community'
import { auditGridCoverage, measureMapPath, prepareMapArea, type SpatialResult, type SpatialTool } from '~/utils/mapGeometry'

const props = defineProps<{
  places: MapFeature[]
  grids: MapFeature[]
  gridId: string
  active: SpatialTool | null
  result: SpatialResult | null
}>()
const emit = defineEmits<{
  start: [kind: SpatialTool]
  undo: []
  finish: []
  reset: []
  close: []
  refresh: []
  locate: [place: MapFeature]
}>()
const { bootstrap } = useAppData()
const boundaries = defineModel<boolean>('boundaries', { required: true })
const gridMode = ref(false)
const gridNames = computed(() => new Map((bootstrap.value?.communities ?? []).map(item => [item.id, item.name])))
const coverage = computed(() => auditGridCoverage(props.places, props.grids, bootstrap.value?.communities ?? []))
const missingNames = computed(() => [...coverage.value.missing].map(id => gridNames.value.get(id) ?? '未知网格').join('、'))
const gridRows = computed(() => {
  const rows = new Map<string, { id: string, places: number, inspections: number, openIssues: number }>()
  for (const place of props.places) {
    const id = place.communityId
    const row = rows.get(id) ?? { id, places: 0, inspections: 0, openIssues: 0 }
    row.places++
    row.inspections += place.inspectionCount ?? 0
    row.openIssues += place.openIssues ?? 0
    rows.set(id, row)
  }
  return [...rows.values()].sort((a,b) => b.places - a.places)
})
function inspectGrid() {
  emit('reset')
  gridMode.value = true
}
function start(kind: SpatialTool) {
  gridMode.value = false
  emit('start', kind)
}
const tools = [
  { kind: 'box', label: '框选' },
  { kind: 'polygon', label: '圈选' },
  { kind: 'line', label: '测距' },
  { kind: 'area', label: '测面积' }
] as const
const area = computed(() => {
  const result = props.result
  return result && (result.kind === 'box' || result.kind === 'polygon') ? prepareMapArea([result.coordinates]) : null
})
const selection = computed(() => {
  const region = area.value
  return region ? props.places.filter(item => region.intersects(item.shape)) : []
})
const highlightedIds = computed(() => gridMode.value
  ? coverage.value.outside.map(item => item.place.id)
  : selection.value.map(item => item.id))
defineExpose({ highlightedIds, inspectGrid })

const measurement = computed(() => {
  if (!props.result) return ''
  const closed = props.result.kind !== 'line'
  const { length, area } = measureMapPath(props.result.coordinates, closed)
  const distance = length >= 1000 ? (length / 1000).toFixed(2) + ' km' : length.toFixed(1) + ' m'
  const surface = area >= 1000000 ? (area / 1000000).toFixed(3) + ' km²' : area.toFixed(1) + ' m²'
  return closed ? `面积 ${surface} · 周长 ${distance}` : `距离 ${distance}`
})
const summary = computed(() => {
  const totals = { 场所: 0, 使用记录: 0, 用途: 0, 排查: 0, 问题: 0, 未完成: 0, 逾期: 0, 待复核: 0 }
  const purposes = new Set<string>()
  for (const item of gridMode.value ? props.places : selection.value) {
    for (const id of item.purposeIds ?? []) purposes.add(id)
    totals.场所++
    totals.使用记录 += item.uses?.length ?? 0
    totals.排查 += item.inspectionCount ?? 0
    totals.问题 += item.issueCount ?? 0
    totals.未完成 += item.openIssues ?? 0
    totals.逾期 += item.overdueCount ?? 0
    totals.待复核 += item.awaitingReview ?? 0
  }
  totals.用途 = purposes.size
  return totals
})
</script>

<template>
  <aside aria-label="空间工具" class="space-y-2 text-sm">
    <header class="flex items-center justify-between">
      <strong>{{ active ? tools.find(item => item.kind === active)?.label : '空间工具' }}</strong>
      <UButton v-if="!active" label="网格统计" icon="i-lucide-grid-2x2" class="ml-auto mr-2" size="xs"
        :variant="gridMode?'solid':'outline'" @click="gridMode ? gridMode=false : inspectGrid()" />
      <UButton color="neutral" variant="ghost" icon="i-lucide-x" size="xs" aria-label="关闭空间工具" @click="emit('close')" />
    </header>
    <template v-if="active">
      <p class="text-muted">{{ active==='box' ? '拖出矩形，或依次点击两个对角。' : '点击添加节点，双击结束绘制。' }}</p>
      <div class="flex flex-wrap gap-2">
        <template v-if="active!=='box'">
          <UButton label="撤回一点" size="sm" color="neutral" variant="outline" @click="emit('undo')" />
          <UButton label="完成" size="sm" @click="emit('finish')" />
        </template>
        <UButton label="取消" size="sm" color="neutral" variant="ghost" @click="emit('reset')" />
      </div>
    </template>
    <template v-else>
      <div class="grid grid-cols-4 gap-1">
        <UButton v-for="tool in tools" :key="tool.kind" :label="tool.label" size="sm" class="justify-center"
          :variant="result?.kind===tool.kind?'solid':'outline'" @click="start(tool.kind)" />
      </div>
      <div v-if="result" class="flex items-center justify-between" role="status">
        <span>{{ measurement }}</span>
        <UButton label="清除" size="xs" color="neutral" variant="ghost" @click="emit('reset')" />
      </div>
      <p v-if="gridMode" class="text-xs text-muted">
        {{ gridId==='all' ? '全部网格' : gridNames.get(gridId) }} · 包含下级网格，仅统计当前筛选中已标注的场所。
      </p>
      <p v-else-if="!result || area" class="text-xs text-muted">仅统计当前筛选中已标注的场所，接触选区边界也计入。</p>
      <template v-if="area || gridMode">
        <dl class="grid grid-cols-4 gap-2 rounded-lg bg-muted p-2">
          <div v-for="(value,label) in summary" :key="label" class="text-center">
            <dt class="text-xs text-muted">{{ label }}</dt>
            <dd class="font-medium tabular-nums">{{ value }}</dd>
          </div>
        </dl>
        <template v-if="gridMode">
          <details v-if="gridRows.length>1">
            <summary class="cursor-pointer">按所属网格查看 {{ gridRows.length }} 个网格</summary>
            <table class="w-full text-right text-xs">
              <thead><tr><th class="text-left">网格</th><th>场所</th><th>排查</th><th>未完成问题</th></tr></thead>
              <tbody>
                <tr v-for="row in gridRows" :key="row.id">
                  <td class="text-left py-1">{{ gridNames.get(row.id) }}</td>
                  <td>{{ row.places }}</td><td>{{ row.inspections }}</td><td>{{ row.openIssues }}</td>
                </tr>
              </tbody>
            </table>
          </details>
          <USwitch v-model="boundaries" label="显示网格边界" size="sm" />
          <div class="flex flex-wrap gap-1 items-center justify-between">
            <strong>疑似超界 {{ coverage.outside.length }} 处</strong>
            <span class="text-xs text-muted">核对所属网格及已绘制的上级边界</span>
          </div>
          <p v-if="missingNames" class="text-xs text-warning">{{ missingNames }} 尚未绘制边界，已跳过对应检查。</p>
          <div v-if="coverage.outside.length" class="max-h-44 overflow-auto divide-y divide-default">
            <button v-for="item in coverage.outside" :key="item.place.id" class="flex items-center w-full p-2 gap-2 text-left hover:bg-muted"
              :title="'定位 ' + item.place.name" @click="emit('locate',item.place)">
              <span class="min-w-0 flex-1">
                <span class="block truncate">{{ item.place.name }}</span>
                <small class="block text-muted">超出 {{ item.grids.join('、') }}</small>
              </span>
              <UIcon name="i-lucide-locate-fixed" />
            </button>
          </div>
        </template>
        <MapSpatialActions v-if="selection.length" :places="selection" @refresh="emit('refresh')" />
        <details v-if="selection.length">
          <summary class="cursor-pointer">已选 {{ selection.length }} 处</summary>
          <div class="max-h-44 overflow-auto">
            <button v-for="item in selection" :key="item.id" class="block truncate w-full p-2 text-left hover:bg-muted"
              :title="item.address" @click="emit('locate',item)">{{ item.name }} · {{ item.address }}</button>
          </div>
        </details>
      </template>
    </template>
  </aside>
</template>
