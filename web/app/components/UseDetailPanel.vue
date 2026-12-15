<script setup lang="ts">
import type { CommunityRecord } from '~/types/community'
import { unitPaths, type PlaceUse, type UnitRecord } from '~/utils/placeUnits'
import { errorMessage } from '~/utils/format'
const props = defineProps<{ pointId: string; returnTo?: string; record?: CommunityRecord<PlaceUse> | null; readonly?: boolean; disabled?: boolean; units?: UnitRecord[] }>()
const emit = defineEmits<{ saved: [record: CommunityRecord<PlaceUse>]; cancel: [] }>()
const editing = ref(!props.record), name = ref(''), data = ref<PlaceUse>(emptyUse()), busy = ref(false), uploading = ref(false), failed = ref(false), error = ref('')
const { purpose } = usePurposeCatalog()
const historyOpen = ref(false)
const localUnits = ref<UnitRecord[]>([])
const units = computed(() => props.units ?? localUnits.value)
const paths = computed(() => unitPaths(units.value))
const unitId = computed({
  get: () => data.value.unitId || '__none',
  set: (value: string) => {
    data.value.unitId = value === '__none' ? '' : value
    if (!data.value.position.trim()) data.value.position = paths.value.get(value) ?? ''
  },
})
const options = computed(() => [
  { value: '__none', label: '不指定单元' },
  ...units.value.filter(item => !item.archived || item.id === data.value.unitId)
    .map(item => ({ value: item.id, label: (paths.value.get(item.id) ?? item.name) + (item.archived ? '（已停用）' : '') })),
])
// The map can open this panel independently of the place record page.
watch(() => props.pointId, async pointId => {
  localUnits.value = []
  if (props.units) return
  try {
    const rows = await $fetch<UnitRecord[]>('/api/records/unit', { query: { parentId: pointId, all: true } })
    if (props.pointId === pointId) localUnits.value = rows
  } catch (e) {
    if (props.pointId === pointId) error.value = errorMessage(e)
  }
}, { immediate: true })
function resetForm() {
  const record=props.record
  name.value=record?.name??''
  data.value=record?{...emptyUse(),...structuredClone(toRaw(record.data))}:emptyUse()
  error.value=''; failed.value=false
}
watch(() => props.record, record => { resetForm(); editing.value=!record }, { immediate: true })
function cancelEdit(){resetForm();if(props.record)editing.value=false;else emit('cancel')}
const dirty=computed(()=>editing.value&&(name.value!==(props.record?.name??'')||JSON.stringify(data.value)!==JSON.stringify(props.record?{...emptyUse(),...props.record.data}:emptyUse())))
defineExpose({dirty, busy:computed(()=>busy.value||uploading.value)})
async function save() {
  if (props.readonly || busy.value || uploading.value || failed.value) return
  if (!name.value.trim() || !data.value.position.trim() || !data.value.purposeId) { error.value = '请填写用途位置、选择用途并填写使用名称'; return }
  busy.value = true; error.value = ''
  try { const result = await $fetch<CommunityRecord<PlaceUse>>(props.record ? `/api/records/use/${props.record.id}` : '/api/records/use', { method: props.record ? 'PUT' : 'POST', body: { name: name.value, parentId: props.pointId, data: data.value, revision: props.record?.revision ?? 0, archived: props.record?.archived ?? false }, retry: 0 }); editing.value = false; emit('saved',result) }
  catch(e) { error.value = errorMessage(e) } finally { busy.value = false }
}
</script>
<template>
  <div class="space-y-4">
    <UAlert v-if="error" :description="error" color="error" />
    <template v-if="editing">
      <UFormField v-if="units.length" label="所属单元">
        <USelect v-model="unitId" :items="options" :disabled="busy" class="w-full" />
      </UFormField>
      <UseFields v-model="data" v-model:name="name" :existing="!!record" :disabled="busy" @busy="uploading=$event" @failed="failed=$event" /><div class="flex gap-2"><UButton label="保存使用情况" :loading="busy" :disabled="uploading || failed" @click="save" /><UButton label="取消" color="neutral" variant="outline" :disabled="busy || uploading" @click="cancelEdit()" /></div></template>
    <template v-else-if="record">
      <RecordTags kind="use" :record-id="record.id" :readonly="readonly || record.archived" />
      <RecordHistory v-model:open="historyOpen" :record-id="record.id" :unit-names="paths" />
      <p class="text-lg font-semibold">{{ purpose(record.data.purposeId)?.data.icon }} {{ record.name }}</p><UBadge>{{ record.data.state }}</UBadge><dl class="detail-grid">
        <div v-if="record.data.unitId"><dt>所属单元</dt><dd>{{ paths.get(record.data.unitId) || '未找到原单元' }}</dd></div>
        <div><dt>用途位置</dt><dd>{{ record.data.position }}</dd></div><div><dt>用途</dt><dd>{{ purpose(record.data.purposeId)?.name }}</dd></div><div v-if="record.data.contact"><dt>联系人</dt><dd>{{ record.data.contact }}</dd></div><div v-if="record.data.phone"><dt>电话</dt><dd>{{ record.data.phone }}</dd></div><ExtraFieldDetails :fields="record.data.fieldSnapshot" :values="record.data.values" /><div v-for="field in ([['startDate','开始日期'],['endDate','结束日期'],['notes','备注']] as const)" v-show="record.data[field[0]]" :key="field[0]"><dt>{{ field[1] }}</dt><dd>{{ record.data[field[0]] }}</dd></div></dl><div class="grid grid-cols-2 gap-2"><a v-for="id in record.data.photoIds" :key="id" :href="`/photos/${id}`" target="_blank"><img :src="`/photos/${id}?size=thumb`" alt="使用情况照片" class="w-full rounded" /></a></div><div class="flex gap-2 flex-wrap">
        <UButton label="变更记录" variant="outline" color="neutral" @click="historyOpen = true" />
        <UButton v-if="!readonly && !record.archived" label="修改使用情况" variant="outline" @click="resetForm();editing=true" /><UButton v-if="!readonly && !disabled && !record.archived && record.data.state !== '已结束'" label="登记检查" :to="{path:'/inspections/new',query:{pointId,useId:record.id,returnTo:returnTo||`/points/${pointId}`}}" /></div></template>
  </div>
</template>
