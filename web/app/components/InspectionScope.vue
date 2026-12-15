<script setup lang="ts">
import type { CommunityRecord, UseData, InspectionScopeValue } from '~/types/community'
import { errorMessage } from '~/utils/format'
const props = defineProps<{ pointId: string; disabled?: boolean }>()
const value = defineModel<InspectionScopeValue>({ required: true })
const emit=defineEmits<{busy:[value:boolean];failed:[value:boolean];invalidUse:[value:boolean];registerIssue:[index:number, additional:boolean]}>()
const types = ref<CommunityRecord<{ items: string[]; fields?: import('~/types/community').PurposeField[] }>[]>([]), uses = ref<CommunityRecord<UseData>[]>([]), error = ref(''), usesLoading = ref(false)
const typeOptions = computed(() => types.value.map(x => ({ label: x.name, value: x.id })))
const extraFields=computed(()=>types.value.find(x=>x.id===value.value.inspectionTypeId)?.data.fields??[])
const extraBusy = ref(false), extraFailed = ref(false)
const useOptions = computed(() => [{ label: '整个场所', value: 'all' }, ...uses.value.filter(x=>x.data.state!=='已结束'||x.id===value.value.useId).map(x => ({ label: [x.data.position,x.name].filter(Boolean).join(' · ') + (x.data.state === '已结束' ? '（已结束）' : ''), value: x.id }))])
const invalidUse = computed(() => !!props.pointId && !!value.value.useId && !uses.value.some(row => row.id === value.value.useId))
watch(invalidUse, invalid => emit('invalidUse', invalid), { immediate: true })
const useOption=useAllOption(computed({get:()=>value.value.useId,set:(id:string)=>{value.value.useId=id}}))
const results = [{label:'正常',value:'normal'},{label:'有问题',value:'issues'},{label:'不适用',value:'na'},{label:'未检查',value:'unchecked'}]
let requestSequence=0
async function loadUses() {
  const request=++requestSequence;usesLoading.value=true;error.value='';uses.value=[]
  try { const rows=props.pointId?await $fetch<CommunityRecord<UseData>[]>('/api/records/use',{query:{parentId:props.pointId}}):[];if(request!==requestSequence)return;uses.value=rows }
  catch(e){if(request===requestSequence)error.value=errorMessage(e)}finally{if(request===requestSequence)usesLoading.value=false}
}
function selectType(id=value.value.inspectionTypeId) {
  if (id !== value.value.inspectionTypeId) {
    // Changing the type destroys field images and values as well as checklist
    // answers. Do not change while an upload is still finishing.
    if (extraBusy.value) return
    const filledChecklist = value.value.checklist.some(x => x.result !== 'unchecked' || x.notes.trim())
    const filledFields = Object.values(value.value.extraValues ?? {}).some(x => x !== '' && x !== null && x !== undefined)
    const hasContent = filledChecklist || filledFields || value.value.extraPhotoIds.length > 0 || extraFailed.value
    if (hasContent && !window.confirm('切换检查类型会清空已填的项目结果、扩展字段及图片，继续吗？')) return
    value.value.extraValues = {}
    value.value.extraPhotoIds = []
  }
  value.value.inspectionTypeId = id
  const selected = types.value.find(x => x.id === id)
  value.value.checklist = (selected?.data.items ?? []).map(name => ({ name, result: 'unchecked', notes: '' }))
}
function chooseItemResult(index: number, result: string) {
  const item = value.value.checklist[index]
  if (props.disabled || !item || item.result === result) return
  item.result = result
  if (result === 'issues') emit('registerIssue', index, false)
}

function markUncheckedNormal(){for(const item of value.value.checklist)if(item.result==='unchecked'&&!item.notes.trim())item.result='normal'}
watch(() => props.pointId, loadUses, { immediate: true })
watch([types, () => value.value.inspectionTypeId], () => { if (value.value.inspectionTypeId && !value.value.checklist.length) selectType() })
onMounted(async () => { try { types.value = await $fetch('/api/records/inspection-type'); if (value.value.inspectionTypeId && !value.value.checklist.length) selectType() } catch(e) { error.value = errorMessage(e) } })
</script>
<template><section class="form-section"><h2>检查内容</h2><UAlert v-if="error" :description="error" color="error" /><div class="field-grid"><UFormField label="检查类型" name="scope.inspectionTypeId" required><USelect :model-value="value.inspectionTypeId" :items="typeOptions" placeholder="请选择" class="w-full" :disabled="disabled" @update:model-value="selectType" /></UFormField><UFormField v-if="pointId && (usesLoading || uses.length || value.useId)" label="检查对象" name="scope.useId"><USelect v-model="useOption" :items="useOptions" placeholder="请重新选择检查对象" class="w-full" :loading="usesLoading" :disabled="disabled||usesLoading" /><p v-if="invalidUse && !usesLoading" class="text-sm text-error">未找到原检查对象，请重试或重新选择。<UButton type="button" label="重试" variant="link" @click="loadUses" /></p></UFormField></div><div v-if="value.checklist.length" class="mt-3 flex items-center justify-between gap-2"><span class="text-sm text-muted">已填 {{ value.checklist.filter(x=>x.result!=='unchecked').length }} / {{ value.checklist.length }} 项</span><UButton label="未填项设为正常" size="sm" color="neutral" variant="outline" :disabled="disabled||!value.checklist.some(x=>x.result==='unchecked'&&!x.notes.trim())" @click="markUncheckedNormal" /></div>
  <div v-for="(item,index) in value.checklist" :key="index" class="check-item">
    <span>{{ item.name }}</span>
    <USelect :model-value="item.result" :aria-label="`${item.name}检查结果`" :items="results" :disabled="disabled" @update:model-value="chooseItemResult(index, $event)" />
    <UInput v-if="item.result === 'issues' || item.result === 'unchecked'" v-model="item.notes" placeholder="情况说明" class="check-note" :disabled="disabled" />
    <UButton v-if="item.result === 'issues'" type="button" icon="i-lucide-plus" label="本项再登记一条问题" size="sm" variant="outline" class="check-note justify-self-start" :disabled="disabled" @click="emit('registerIssue', index, true)" />
  </div>
  <ExtraFieldValues v-if="extraFields.length" v-model="value.extraValues" v-model:photo-ids="value.extraPhotoIds" :fields="extraFields" phase="site" :disabled="disabled" @busy="extraBusy=$event;emit('busy',$event)" @failed="extraFailed=$event;emit('failed',$event)" /></section></template>
<style scoped>.check-item{display:grid;grid-template-columns:1fr 120px;gap:8px;align-items:center;margin-top:12px}.check-note{grid-column:1/-1}</style>
