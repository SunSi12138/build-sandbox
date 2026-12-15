<script setup lang="ts">
import type { MapFeature } from '~/types/community'
import { measureMapPath, prepareMapArea, type SpatialResult, type SpatialTool } from '~/utils/mapGeometry'

const props = defineProps<{
  places: MapFeature[]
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
const highlightedIds = computed(() => selection.value.map(item => item.id))
defineExpose({ highlightedIds })

const measurement = computed(() => {
  if (!props.result) return ''
  const closed = props.result.kind !== 'line'
  const { length, area } = measureMapPath(props.result.coordinates, closed)
  const distance = length >= 1000 ? (length / 1000).toFixed(2) + ' km' : length.toFixed(1) + ' m'
  const surface = area >= 1000000 ? (area / 1000000).toFixed(3) + ' km²' : area.toFixed(1) + ' m²'
  return closed ? `面积 ${surface} · 周长 ${distance}` : `距离 ${distance}`
})
const summary = computed(() => {
  const totals = { 场所: 0, 使用记录: 0, 排查: 0, 问题: 0, 未完成: 0, 逾期: 0, 待复核: 0 }
  for (const item of selection.value) {
    totals.场所++
    totals.使用记录 += item.uses?.length ?? 0
    totals.排查 += item.inspectionCount ?? 0
    totals.问题 += item.issueCount ?? 0
    totals.未完成 += item.openIssues ?? 0
    totals.逾期 += item.overdueCount ?? 0
    totals.待复核 += item.awaitingReview ?? 0
  }
  return totals
})
</script>

<template>
  <aside aria-label="空间工具" class="space-y-2 text-sm">
    <header class="flex items-center justify-between">
      <strong>{{ active ? tools.find(item => item.kind === active)?.label : '空间工具' }}</strong>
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
          :variant="result?.kind===tool.kind?'solid':'outline'" @click="emit('start', tool.kind)" />
      </div>
      <div v-if="result" class="flex items-center justify-between" role="status">
        <span>{{ measurement }}</span>
        <UButton label="清除" size="xs" color="neutral" variant="ghost" @click="emit('reset')" />
      </div>
      <p v-if="!result || area" class="text-xs text-muted">仅统计当前筛选中已标注的场所，接触选区边界也计入。</p>
      <template v-if="area">
        <dl class="grid grid-cols-4 gap-2 rounded-lg bg-muted p-2">
          <div v-for="(value,label) in summary" :key="label" class="text-center">
            <dt class="text-xs text-muted">{{ label }}</dt>
            <dd class="font-medium tabular-nums">{{ value }}</dd>
          </div>
        </dl>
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
