<script setup lang="ts">
import { detailReturn, relatedPlace } from '~/utils/detailNavigation'
import type { CampaignDetailDto } from '~/types/api'
import { errorMessage, queryText } from '~/utils/format'
import { downloadWord } from '~/utils/wordDownload'
const route = useRoute()
const id = computed(() => String(route.params.id))
const detail = ref<CampaignDetailDto | null>(null), loading = ref(true), error = ref(''), deleteOpen = ref(false), deleting = ref(false), actionError = ref(''), downloading = ref(false)
const back = computed(() => detailReturn(queryText(route.query.returnTo), '/campaigns'))
const toast = useToast()
const { bootstrap, load: loadBootstrap } = useAppData()
const campaignFields = computed(() => detail.value?.campaign.fieldSnapshot
  ?? bootstrap.value?.campaignTypes?.find(t => t.id === detail.value?.campaign.typeId)?.fields ?? [])
onMounted(() => { void loadBootstrap() })
useHead({ title: () => `${detail.value?.campaign.name ?? '整治详情'} · 社区管理` })
const photoGroups = computed(() => [{ label: '整治前', photos: detail.value?.photos.filter(photo => photo.phase === 'before') ?? [] }, { label: '整治中', photos: detail.value?.photos.filter(photo => photo.phase === 'process') ?? [] }, { label: '整治后', photos: detail.value?.photos.filter(photo => photo.phase === 'after') ?? [] }])
async function load() {
  const recordId = id.value
  loading.value = true
  error.value = ''
  detail.value = null
  deleteOpen.value = false
  actionError.value = ''
  try {
    const value = await $fetch<CampaignDetailDto>(`/api/campaigns/${recordId}`)
    if (id.value === recordId) detail.value = value
  } catch (value) {
    if (id.value === recordId) error.value = errorMessage(value)
  } finally {
    if (id.value === recordId) loading.value = false
  }
}
async function remove() {
  if (deleting.value) return
  deleting.value = true; actionError.value = ''
  try { await $fetch(`/api/campaigns/${id.value}`, { method: 'DELETE', query: { confirm: true }, retry: 0 }); deleteOpen.value = false; toast.add({ title: '已删除', color: 'success', duration: 2000 }); await navigateTo(detail.value?.campaign.pointTemporary && back.value.startsWith('/points/') ? '/campaigns' : back.value) }
  catch (value) { actionError.value = errorMessage(value) }
  finally { deleting.value = false }
}
async function exportRecord() {
  downloading.value = true; actionError.value = ''
  try { await downloadWord(`/api/campaigns/${id.value}/export/record`, '整治记录单.docx') }
  catch (value) { actionError.value = errorMessage(value) }
  finally { downloading.value = false }
}
watch(id, load, { immediate: true })
</script>
<template>
  <div class="page-stack">
    <PageHeader :title="detail?.campaign.name ?? '整治详情'" :back="back" centered>
      <template v-if="detail" #actions>
        <DetailAction label="导出整治记录单" icon="i-lucide-file-down" :loading="downloading"
          data-testid="export-campaign-record" @click="exportRecord" />
        <DetailAction label="删除整治" icon="i-lucide-trash-2" color="error"
          data-testid="campaign-delete" @click="actionError = ''; deleteOpen = true" />
      </template>
    </PageHeader>
    <UAlert v-if="actionError && !deleteOpen" :description="actionError" color="error" variant="subtle" />
    <PageState :loading="loading" :error="error" @retry="load"><template v-if="detail">
      <RecordTags kind="campaign" :record-id="id">
        <div class="flex items-center gap-2">
          <UIcon name="i-lucide-map-pin" class="shrink-0 text-muted" />
          <NuxtLink :to="relatedPlace(detail.campaign.pointId, back, route.fullPath)" class="text-primary break-all">
            {{ detail.campaign.pointName }}
          </NuxtLink>
          <StatusBadge v-if="detail.campaign.pointTemporary" tone="outline">临时</StatusBadge>
        </div>
      </RecordTags>
      <section class="panel">
        <div class="panel-head">
          <h2 class="section-title">基本信息</h2>
          <UButton :to="{ path: '/campaigns/new', query: { edit: id, returnTo: back } }"
            icon="i-lucide-pencil" label="编辑信息" variant="link" />
        </div>
        <dl class="detail-grid panel-body">
          <div><dt>整治类型</dt><dd>{{ detail.campaign.typeName }}</dd></div>
          <div><dt>所属网格</dt><dd>{{ detail.campaign.communityName }}</dd></div>
          <div class="detail-wide"><dt>整治地点</dt><dd>{{ detail.campaign.location }}</dd></div>
          <div><dt>整治日期</dt><dd>{{ detail.campaign.date }}</dd></div>
          <ExtraFieldDetails :fields="campaignFields" :values="detail.campaign.extraValues" />
        </dl>
      </section>
      <section class="panel"><div class="panel-head"><h2 class="section-title">整治内容</h2></div><p class="panel-body whitespace-pre-wrap">{{ detail.campaign.content }}</p></section>
      <section v-if="detail.campaign.outcome" class="panel"><div class="panel-head"><h2 class="section-title">整治成效</h2></div><p class="panel-body whitespace-pre-wrap">{{ detail.campaign.outcome }}</p></section>
      <section v-for="group in photoGroups" :key="group.label" class="panel"><div class="panel-head"><h2 class="section-title">{{ group.label }}照片</h2></div><div class="panel-body"><IssuePhotos :photos="group.photos" :label="group.label" /></div></section>
      <section v-if="detail.campaign.notes" class="panel"><div class="panel-head"><h2 class="section-title">备注</h2></div><p class="panel-body whitespace-pre-wrap">{{ detail.campaign.notes }}</p></section>
    </template></PageState>
    <UModal v-model:open="deleteOpen" :title="`删除整治「${detail?.campaign.name ?? ''}」？`" :description="detail?.campaign.pointTemporary ? '若这是该临时场所最后一条检查或整治，场所及其场所照片也将删除。删除后无法恢复' : '整治记录和照片将被删除，无法恢复'" :dismissible="!deleting" :close="!deleting" :ui="{ content: 'mobile-dialog max-w-[560px]' }"><template #body><UAlert v-if="actionError" :description="actionError" color="error" variant="subtle" /></template><template #footer><UButton label="取消" color="neutral" variant="outline" :disabled="deleting" @click="deleteOpen = false" /><UButton label="删除" color="error" :loading="deleting" data-testid="campaign-delete-confirm" @click="remove" /></template></UModal>
  </div>
</template>
