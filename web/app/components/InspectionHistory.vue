<script setup lang="ts">
import type { InspectionDetailDto, IssueDto, PointDetailDto } from '~/types/api'
import { errorMessage, statusColor, statusLabel } from '~/utils/format'
import { inspectionHistory } from '~/utils/inspectionHistory'

const props = defineProps<{
  pointId: string
  useId: string
  typeId: string
  date: string
  initial: PointDetailDto | null
  disabled: boolean
}>()
const emit = defineEmits<{ refreshed: [point: PointDetailDto]; busy: [value: boolean] }>()
const toast = useToast()
const point = shallowRef(props.initial?.point.id === props.pointId ? props.initial : null)
const loading = ref(false)
const error = ref('')
const showAll = ref(false)
const history = computed(() => point.value ? inspectionHistory(point.value, props.useId, props.typeId, props.date) : null)
const previous = computed(() => history.value?.previous)
const resultLabels = { normal: '未发现问题', issues: '发现问题', incomplete: '未完成检查' }
const openIssues = computed(() => history.value?.open ?? [])
const visibleIssues = computed(() => showAll.value ? openIssues.value : openIssues.value.slice(0, 3))
const selectedIssue = ref('')
const expanded = ref('')
const fetching = ref('')
const detail = shallowRef<InspectionDetailDto | null>(null)
const batchMode = ref<'feedback' | 'review'>('feedback')
const batchOpen = ref(false)
const batchBusy = ref(false)
const returnOpen = ref(false)
const returning = ref(false)
const returnTarget = shallowRef<IssueDto | null>(null)
const returnReason = ref('')
const returnError = ref('')
const busy = computed(() => returning.value || batchBusy.value)
const locked = computed(() => props.disabled || loading.value || !!fetching.value || busy.value)
const request = new AbortController()
let selection = 0

watch(busy, value => emit('busy', value))
watch(() => props.useId, () => {
  selection++
  fetching.value = ''
  detail.value = null
  expanded.value = ''
  showAll.value = false
})

async function load() {
  if (loading.value) return
  loading.value = true
  error.value = ''
  try {
    const latest = await $fetch<PointDetailDto>(`/api/points/${encodeURIComponent(props.pointId)}`, { signal: request.signal })
    if (request.signal.aborted) return
    point.value = latest
    emit('refreshed', latest)
  } catch (e) {
    if (!request.signal.aborted) error.value = errorMessage(e)
  } finally { loading.value = false }
}

async function saved() {
  toast.add({ title: '已更新原检查的问题记录', color: 'success' })
  expanded.value = ''
  await load()
}

async function inspect(issue: IssueDto, action: 'progress' | 'batch') {
  if (locked.value) return
  if (action === 'progress' && expanded.value === issue.id) { expanded.value = ''; return }
  const version = ++selection
  fetching.value = issue.id
  expanded.value = ''
  try {
    const current = await $fetch<InspectionDetailDto>(`/api/inspections/${encodeURIComponent(issue.inspectionId)}`, { signal: request.signal })
    if (version !== selection || request.signal.aborted) return
    const target = current.issues.find(item => item.id === issue.id)
    if (!target || target.voided || current.inspection.voided || target.revision !== issue.revision || target.status !== issue.status
        || current.inspection.pointId !== props.pointId || (props.useId && current.inspection.useId !== props.useId)) {
      toast.add({ title: '原问题已有变更，请查看刷新后的记录', color: 'warning' })
      await load()
      return
    }
    detail.value = current
    if (action === 'progress') {
      expanded.value = issue.id
    } else {
      batchMode.value = issue.status === 'pending' ? 'feedback' : 'review'
      selectedIssue.value = issue.id
      await nextTick()
      if (version === selection && !request.signal.aborted && !props.disabled) batchOpen.value = true
    }
  } catch (e) {
    if (version === selection && !request.signal.aborted) toast.add({ title: errorMessage(e), color: 'error' })
  } finally { if (version === selection) fetching.value = '' }
}

function beginReturn(issue: IssueDto) {
  returnTarget.value = issue
  returnReason.value = ''
  returnError.value = ''
  returnOpen.value = true
}

async function returnIssue() {
  const issue = returnTarget.value
  if (!issue || locked.value) return
  returning.value = true
  returnError.value = ''
  try {
    await $fetch(`/api/issues/${encodeURIComponent(issue.id)}/return`, {
      method: 'POST', body: { revision: issue.revision, reason: returnReason.value.trim() }, retry: 0,
    })
    returnOpen.value = false
    await saved()
  } catch (e) { returnError.value = errorMessage(e) }
  finally { returning.value = false }
}

onMounted(() => { if (!point.value) void load() })
onBeforeUnmount(() => { request.abort(); emit('busy', false) })
onBeforeRouteLeave(() => {
  if (returning.value) return false
  if (returnOpen.value && returnReason.value.trim()) return window.confirm('退回原因尚未保存，离开并放弃填写吗？')
})
</script>

<template>
  <section class="form-section space-y-3" data-testid="inspection-history">
    <div class="flex items-center justify-between gap-2">
      <h2>{{ useId ? '该对象的检查记录' : '本场所的检查记录' }}</h2>
      <UButton type="button" label="刷新" variant="link" icon="i-lucide-refresh-cw" :loading="loading" :disabled="locked" @click="load" />
    </div>
    <UAlert v-if="error" title="检查记录加载失败" :description="error" color="warning" variant="subtle" />
    <template v-else-if="history">
      <div v-if="previous" class="space-y-1 text-sm">
        <p class="font-medium">{{ typeId ? '上次同类检查' : '上次检查' }} · {{ previous.date }} · {{ resultLabels[previous.result] }}</p>
        <p class="text-muted">{{ previous.useName || '整个场所' }} · {{ previous.inspectionTypeName || '常规检查' }} · {{ previous.inspector }}</p>
        <p v-if="previous.issueCount">发现 {{ previous.issueCount }} 条问题，尚有 {{ previous.openIssueCount }} 条未办结</p>
        <p v-if="previous.result === 'incomplete'">{{ previous.incompleteReason }}</p>
        <p v-if="previous.notes" class="whitespace-pre-wrap break-words">{{ previous.notes }}</p>
      </div>
      <p v-else class="text-sm text-muted">{{ typeId ? '暂无同类检查记录' : '暂无历史检查记录' }}</p>
      <p class="text-sm font-medium">历史未结问题 · {{ openIssues.length }} 条</p>
      <p v-if="openIssues.length" class="text-xs text-muted">包含各检查类型。办理后立即更新原检查记录，清空本次草稿不会撤销办理。</p>
      <article v-for="{ issue, inspection } in visibleIssues" :key="issue.id" class="space-y-2 border-t border-default pt-3 text-sm">
        <div class="flex items-start justify-between gap-2">
          <p class="min-w-0 whitespace-pre-wrap break-words font-medium">{{ issue.description }}</p>
          <StatusBadge :tone="statusColor(issue.status)">{{ statusLabel(issue.status) }}</StatusBadge>
        </div>
        <p class="text-muted">{{ inspection.useName || '整个场所' }} · {{ inspection.inspectionTypeName || '常规检查' }} · {{ issue.inspectionDate }}</p>
        <p :class="issue.overdue ? 'text-error' : 'text-muted'">{{ issue.responsibleUnit }} · {{ issue.overdue ? '已逾期' : '整改期限' }} {{ issue.deadline }}</p>
        <p v-if="issue.requirement" class="whitespace-pre-wrap break-words">整改要求　{{ issue.requirement }}</p>
        <p v-if="issue.status === 'feedback'" class="whitespace-pre-wrap break-words">整改反馈　{{ issue.feedbackNotes }}</p>
        <div class="flex flex-wrap gap-2">
          <UButton type="button" size="sm" variant="outline" color="neutral" :disabled="locked" :aria-expanded="expanded === issue.id" :label="expanded === issue.id ? '收起' : '查看照片与跟进'" @click="inspect(issue, 'progress')" />
          <UButton type="button" size="sm" :label="issue.status === 'pending' ? '记录整改反馈' : '复核通过'" :disabled="locked" @click="inspect(issue, 'batch')" />
          <UButton v-if="issue.status === 'feedback'" type="button" size="sm" variant="outline" color="warning" label="退回整改" :disabled="locked" @click="beginReturn(issue)" />
        </div>
        <p v-if="fetching === issue.id" class="text-muted">读取原检查记录中…</p>
        <div v-if="expanded === issue.id && detail">
          <IssuePhotoGroups :photos="detail.issueDetails?.find(item => item.issue.id === issue.id)?.photos ?? []" />
          <IssueProgress :issue="issue" @saved="saved" />
        </div>
      </article>
      <UButton v-if="openIssues.length > 3" type="button" color="neutral" variant="link" :label="showAll ? '收起更多问题' : `显示其余 ${openIssues.length - 3} 条问题`" @click="showAll = !showAll" />
    </template>
    <InspectionBatch v-if="detail" v-model:open="batchOpen" :detail="detail" :mode="batchMode" :selected-issue="selectedIssue" @busy="batchBusy = $event" @saved="saved" />
    <UModal v-model:open="returnOpen" title="退回原问题继续整改" :dismissible="!returning" :close="!returning">
      <template #body>
        <p class="mb-3 whitespace-pre-wrap text-sm">{{ returnTarget?.description }}</p>
        <UFormField label="退回原因">
          <UTextarea v-model="returnReason" :rows="3" :maxlength="8000" class="w-full" :disabled="returning" />
        </UFormField>
        <UAlert v-if="returnError" :description="returnError" color="error" class="mt-3" />
      </template>
      <template #footer>
        <UButton type="button" label="取消" variant="outline" :disabled="returning" @click="returnOpen = false" />
        <UButton type="button" label="确认退回" color="warning" :loading="returning" @click="returnIssue" />
      </template>
    </UModal>
  </section>
</template>
