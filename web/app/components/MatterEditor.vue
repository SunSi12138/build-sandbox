<script setup lang="ts">
import type { MatterDto, MatterWriteRequest, MatterDetailDto, PointDetailDto } from '~/types/api'
import type { FormError } from '@nuxt/ui'
import { errorMessage, todayLocal, queryText } from '~/utils/format'
import { matterSources } from '~/utils/matters'
const props = defineProps<{ initial?: MatterDetailDto | null }>()
const emit = defineEmits<{ saved: [matter: MatterDto] }>()
const route = useRoute()
const { bootstrap, load } = useAppData()
const drafts = useDraftRecovery('street-eco.matter-draft.v1', 1, 'data')
const state = reactive({ title: '', source: 'public', receivedDate: todayLocal(), content: '', pointIds: [] as string[], inspectionIds: [] as string[], activityIds: [] as string[], location: '', deadline: '', handler: '', referenceNumber: '', contact: '', phone: '', tagIds: [] as string[] })
const groups = [
  { key: 'pointIds', resource: 'points', label: '关联点位' },
  { key: 'inspectionIds', resource: 'inspections', label: '关联排查' },
  { key: 'activityIds', resource: 'activities', label: '关联活动' },
] as const
type Choice = { value: string; label: string }
const choices = reactive<Record<(typeof groups)[number]['key'], Choice[]>>({ pointIds: [], inspectionIds: [], activityIds: [] })
function fromPoint() {
  const id = queryText(route.query.pointId)
  return /^[0-9a-f]{32}$/.test(id) ? [id] : []
}
async function resolvePoint() {
  const id = state.pointIds[0]
  if (!id || choices.pointIds.length) return
  const { point } = await $fetch<PointDetailDto>('/api/points/' + encodeURIComponent(id))
  choices.pointIds = [{ value: id, label: point.name }]
}
const saving = ref(false), loading = ref(true), error = ref(''), completed = ref(false), leaveOpen = ref(false)
let original = '', resolveLeave: ((value: boolean) => void) | undefined
const ready = ref(false), restored = ref(false)
const dirty = computed(() => !loading.value && JSON.stringify(state) !== original)
const useful = computed(() => Boolean(state.title || state.content || state.location || state.deadline || state.referenceNumber || state.contact || state.phone || state.tagIds.length || state.inspectionIds.length || state.activityIds.length || JSON.stringify(state.pointIds) !== JSON.stringify(fromPoint())))
function restoreDraft() {
  try {
    const data = drafts.read<Partial<typeof state> & { pointId?: string; choices?: typeof choices }>()
    if (!data) return
    for (const key of ['title','source','receivedDate','content','location','deadline','handler','referenceNumber','contact','phone'] as const) {
      if (typeof data[key] === 'string') state[key] = data[key]
    }
    if (data.pointId && /^[0-9a-f]{32}$/.test(data.pointId)) state.pointIds = [data.pointId]
    for (const { key } of groups) {
      const values = data[key]
      if (Array.isArray(values)) state[key] = values.filter(id => typeof id === 'string').slice(0, 1000)
      const saved = data.choices?.[key]
      if (Array.isArray(saved)) choices[key] = saved.filter(o => o && state[key].includes(o.value) && typeof o.label === 'string')
    }
    if (Array.isArray(data.tagIds)) state.tagIds = data.tagIds.filter((id): id is string => typeof id === 'string').slice(0, 30)
    restored.value = true
  } catch { error.value = drafts.error.value }
}
function persistDraft() {
  if (!ready.value || props.initial || completed.value) return true
  if (!useful.value) { drafts.clear(); return true }
  return drafts.flush(() => ({ ...state, choices }))
}
async function resetDraft() {
  drafts.clear()
  Object.assign(state, { title:'', source:'public', receivedDate:todayLocal(), content:'', pointIds:fromPoint(), inspectionIds:[], activityIds:[],
    location:'', deadline:'', handler:bootstrap.value?.settings.defaultInspector ?? '', referenceNumber:'', contact:'', phone:'', tagIds:[] })
  for (const { key } of groups) choices[key] = []
  restored.value = false
  loading.value = true
  try { await resolvePoint() } catch (cause) { state.pointIds = []; error.value = errorMessage(cause) }
  finally { loading.value = false }
}
watch(state, () => {
  if (!ready.value || props.initial || completed.value) return
  if (useful.value) drafts.schedule(() => ({ ...state, choices }))
  else drafts.clear()
}, { deep: true })
watch(() => props.initial, detail => {
  if (!detail) return
  const value = detail.matter
  choices.pointIds = value.points.map(p => ({ value: p.id, label: p.name }))
  choices.inspectionIds = detail.inspections.map(i => ({ value: i.id, label: i.pointName + ' · ' + i.date }))
  choices.activityIds = detail.activities.map(a => ({ value: a.id, label: a.name + ' · ' + a.date }))
  for (const { key } of groups) state[key] = choices[key].map(o => o.value)
  Object.assign(state, {
    title: value.title, source: value.source, receivedDate: value.receivedDate, content: value.content,
    location: value.location, deadline: value.deadline ?? '', handler: value.handler,
    referenceNumber: value.referenceNumber, contact: value.contact, phone: value.phone, tagIds: value.tags.map(tag => tag.id)
  })
}, { immediate: true })
onMounted(async () => {
  window.addEventListener('beforeunload', beforeUnload)
  try {
    await load()
    if (!props.initial) {
      state.handler = bootstrap.value?.settings.defaultInspector ?? ''
      state.pointIds = fromPoint()
    }
    original = JSON.stringify(state)
    if (!props.initial) { restoreDraft(); await resolvePoint() }
  } catch (cause) {
    error.value = errorMessage(cause)
    if (!original) original = JSON.stringify(state)
    if (state.pointIds.length && !choices.pointIds.length) state.pointIds = []
  } finally {
    ready.value = true
    loading.value = false
  }
})
function validate(): FormError[] {
  const errors: FormError[] = []
  if (!state.title.trim()) errors.push({ name: 'title', message: '请填写事项标题' })
  if (!state.content.trim()) errors.push({ name: 'content', message: '请填写事项内容' })
  if (!state.receivedDate || state.receivedDate > todayLocal()) errors.push({ name: 'receivedDate', message: '接收日期不能晚于今天' })
  if (state.deadline && state.deadline < state.receivedDate) errors.push({ name: 'deadline', message: '办理期限不能早于接收日期' })
  return errors
}
async function save() {
  if (saving.value || loading.value || validate().length) return
  saving.value = true; error.value = ''
  const body: MatterWriteRequest = { ...state, deadline: state.deadline || null }
  if (props.initial) {
    const old = JSON.parse(original) as typeof state
    for (const key of ['tagIds', 'pointIds', 'inspectionIds', 'activityIds'] as const)
      if (JSON.stringify(old[key]) === JSON.stringify(state[key])) delete body[key]
  }
  try { const matter = await $fetch<MatterDto>(props.initial ? `/api/matters/${props.initial.matter.id}` : '/api/matters', { method: props.initial ? 'PUT' : 'POST', body, retry: 0 }); completed.value = true; if (!props.initial) drafts.clear(); emit('saved', matter) }
  catch (cause) { error.value = errorMessage(cause) } finally { saving.value = false }
}
function finishLeave(value: boolean) { leaveOpen.value = false; resolveLeave?.(value); resolveLeave = undefined }
function guardLeave() { if (saving.value) return false; if (completed.value || !dirty.value) return true; if (!props.initial && persistDraft()) return true; leaveOpen.value = true; return new Promise<boolean>(resolve => { resolveLeave = resolve }) }
function beforeUnload(event: BeforeUnloadEvent) { const stored = !props.initial && persistDraft(); if (!completed.value && (saving.value || (dirty.value && (props.initial || !stored)))) { event.preventDefault(); event.returnValue = '' } }
onBeforeRouteLeave(guardLeave); onBeforeRouteUpdate(guardLeave)
onBeforeUnmount(() => { persistDraft(); window.removeEventListener('beforeunload', beforeUnload); resolveLeave?.(false) })
</script>
<template><UForm id="matter-form" :state="state" :validate="validate" class="space-y-3" @submit="save"><UAlert role="alert" v-if="error" :description="error" color="error" />
<div v-if="!initial && (restored || drafts.savedAt.value)" class="flex items-center justify-between gap-2 text-xs text-muted"><span>{{ restored ? '已恢复事项草稿' : '草稿已保存到此浏览器' }}</span><UButton type="button" label="清空草稿" color="neutral" variant="link" @click="resetDraft" /></div>
<div class="form-sections"><section class="form-section"><h2>事项信息</h2><div class="field-grid">
<UFormField label="事项标题" name="title" required class="field-full"><UInput v-model="state.title" :maxlength="200" class="w-full" :disabled="saving || loading" data-testid="matter-title" /></UFormField>
<UFormField label="来源" name="source" required><USelect v-model="state.source" :items="matterSources" class="w-full" :disabled="saving || loading" data-testid="matter-source" /></UFormField>
<UFormField label="接收日期" name="receivedDate" required><UInput v-model="state.receivedDate" type="date" :max="todayLocal()" class="w-full" :disabled="saving || loading" /></UFormField>
<UFormField label="事项内容" name="content" required class="field-full"><UTextarea v-model="state.content" :rows="5" :maxlength="12000" class="w-full" :disabled="saving || loading" data-testid="matter-content" /></UFormField>
<UFormField label="涉及地点" class="field-full"><UInput v-model="state.location" :maxlength="1000" class="w-full" :disabled="saving || loading" /></UFormField>
<UFormField label="办理期限" name="deadline"><UInput v-model="state.deadline" type="date" :min="state.receivedDate" class="w-full" :disabled="saving || loading" /></UFormField>
<UFormField label="经办人"><NameTagsInput v-model="state.handler" :maxlength="200" :disabled="saving || loading" /></UFormField>
<UFormField label="交办编号" class="field-full"><UInput v-model="state.referenceNumber" :maxlength="200" class="w-full" :disabled="saving || loading" /></UFormField>
<UFormField label="联系人"><UInput v-model="state.contact" :maxlength="100" class="w-full" :disabled="saving || loading" /></UFormField>
<UFormField label="联系方式"><UInput v-model="state.phone" :maxlength="100" type="tel" class="w-full" :disabled="saving || loading" /></UFormField>
</div></section><section class="form-section"><h2>标签与关联</h2><div class="field-grid">
<UFormField label="标签" class="field-full"><TagPicker v-model="state.tagIds" :disabled="saving || loading" /></UFormField>
<template v-if="ready && !loading">
  <UFormField v-for="group in groups" :key="group.key" :label="group.label" class="field-full">
    <RelationPicker v-model="state[group.key]" :resource="group.resource" :label="group.label" :selected="choices[group.key]"
      :disabled="saving" @selection="choices[group.key] = $event" />
  </UFormField>
</template>
</div></section></div><div class="form-actions"><UButton :to="initial ? `/matters/${initial.matter.id}` : '/matters'" label="取消" color="neutral" variant="outline" :disabled="saving" /><UButton type="submit" label="保存事项" :loading="saving" :disabled="loading" data-testid="matter-save" /></div></UForm>
<UModal v-model:open="leaveOpen" title="放弃未保存的事项？" description="本次输入不会保存" :dismissible="false" :close="false"><template #footer><UButton label="继续编辑" color="neutral" variant="outline" @click="finishLeave(false)" /><UButton label="离开" color="error" @click="finishLeave(true)" /></template></UModal>
</template>
