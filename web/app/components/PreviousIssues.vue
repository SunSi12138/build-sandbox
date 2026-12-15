<script setup lang="ts">
import type { IssueDto, InspectionDetailDto, PointDetailDto } from '~/types/api'
import { errorMessage } from '~/utils/format'

const props = defineProps<{ pointId: string; disabled: boolean }>()
const notes = defineModel<string>('notes', { required: true })
const toast = useToast()
const issues = ref<IssueDto[]>([]), error = ref(''), loading = ref(false)
const detail = ref<InspectionDetailDto>(), selected = ref(''), open = ref(false)
const mode = ref<'feedback' | 'review'>('feedback')
const returning = ref<IssueDto>(), reason = ref(''), saving = ref(false), returnError = ref('')
const request = useLatestRequest()
async function load() {
  const task = request.start()
  loading.value = true
  error.value = ''
  try {
    const point = await $fetch<PointDetailDto>('/api/points/' + props.pointId, { signal: task.signal })
    if (task.isCurrent()) issues.value = point.openIssues
  } catch (cause) { if (task.isCurrent()) error.value = errorMessage(cause) }
  finally { if (task.isCurrent()) loading.value = false }
}
watch(() => props.pointId, () => { issues.value = []; void load() }, { immediate: true })
async function processIssue(issue: IssueDto) {
  const task = request.start()
  loading.value = true
  error.value = ''
  try {
    const data = await $fetch<InspectionDetailDto>('/api/inspections/' + issue.inspectionId, { signal: task.signal })
    if (!task.isCurrent()) return
    const current = data.issues.find(item => item.id === issue.id)
    if (!current || current.pointId !== props.pointId || current.status !== issue.status) {
      await load()
      toast.add({ title: '问题状态已变化，请重新选择' })
      return
    }
    mode.value = current.status === 'pending' ? 'feedback' : 'review'
    selected.value = issue.id
    detail.value = { ...data, issues: [current] }
    await nextTick()
    if (task.isCurrent()) open.value = true
  } catch (cause) { if (task.isCurrent()) error.value = errorMessage(cause) }
  finally { if (task.isCurrent()) loading.value = false }
}
function saved() {
  toast.add({ title: '已更新原排查记录', color: 'success' })
  void load()
}
async function sendBack() {
  if (!returning.value || saving.value) return
  saving.value = true
  try {
    await $fetch('/api/issues/' + returning.value.id + '/return', { method: 'POST', body: { reason: reason.value }, retry: 0 })
    returning.value = undefined
    saved()
  } catch (cause) { returnError.value = errorMessage(cause) }
  finally { saving.value = false }
}
function markPending(issue: IssueDto) {
  const line = issue.inspectionDate + ' 排查问题仍未处理：' + issue.description
  if (!('\n' + notes.value + '\n').includes('\n' + line + '\n')) {
    const next = [notes.value, line].filter(Boolean).join('\n')
    if (next.length > 8000) {
      toast.add({ title: '本次备注将超过 8000 字，请先精简备注', color: 'warning' })
      return
    }
    notes.value = next
  }
  toast.add({ title: '已记入本次排查备注，原问题保持待整改' })
}
</script>
<template>
  <section v-if="issues.length || error || loading" class="form-section" data-testid="previous-issues">
    <h2>历史未闭环问题 <span class="text-sm text-muted">{{ issues.length }}</span></h2>
    <p class="text-xs text-muted">反馈、复核和退回会立即保存到原排查。仍未处理的情况可记入本次排查备注。</p>
    <UAlert v-if="error" :description="error" color="error" />
    <UButton v-if="error" type="button" variant="link" label="重试" @click="load" />
    <article v-for="issue in issues" :key="issue.id" class="space-y-2 border-b border-[var(--divider)] py-3 last:border-0">
      <div class="flex flex-wrap items-center gap-2 text-xs text-muted">
        <StatusBadge :tone="issue.overdue ? 'danger' : 'warning'">{{ issue.status === 'pending' ? '待整改' : '待复核' }}</StatusBadge>
        <span>{{ issue.inspectionDate }} 排查</span><span>期限 {{ issue.deadline }}</span>
      </div>
      <p class="whitespace-pre-wrap break-words text-sm">{{ issue.description }}</p>
      <p class="text-sm text-muted">{{ issue.status === 'feedback' ? issue.feedbackNotes : issue.requirement }}</p>
      <div class="flex flex-wrap gap-2">
        <UButton type="button" :disabled="loading || disabled" :label="issue.status === 'pending' ? '记录反馈' : '复核问题'" @click="processIssue(issue)" />
        <UButton v-if="issue.status === 'pending'" type="button" label="仍未处理" color="neutral" variant="outline" :disabled="loading || disabled" @click="markPending(issue)" />
        <UButton v-else type="button" label="退回整改" color="neutral" variant="outline" :disabled="loading || disabled" @click="returning = issue; reason = ''; returnError = ''" />
      </div>
    </article>
  </section>
  <InspectionBatch v-if="detail" v-model:open="open" :mode="mode" :detail="detail" :selected-issue="selected" @saved="saved" />
  <UModal :open="!!returning" title="退回整改" :dismissible="!saving" :close="!saving" @update:open="value => { if (!value) returning = undefined }">
    <template #body><p>{{ returning?.description }}</p><UFormField label="退回原因"><UTextarea v-model="reason" :maxlength="8000" class="w-full" /></UFormField><UAlert v-if="returnError" :description="returnError" color="error" /></template>
    <template #footer><UButton type="button" color="neutral" variant="outline" label="取消" :disabled="saving" @click="returning = undefined" /><UButton type="button" label="确认退回" :loading="saving" @click="sendBack" /></template>
  </UModal>
</template>
