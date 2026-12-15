<script setup lang="ts">
import type { MatterDetailDto, MatterLinkDto, TagDto } from '~/types/api'
import { errorMessage } from '~/utils/format'
const props = defineProps<{
  kind: 'point' | 'inspection' | 'issue' | 'activity' | 'matter'
  id: string
  tags?: TagDto[]
  matters?: MatterLinkDto[]
  detail?: MatterDetailDto
  pointId?: string | null
  pointName?: string
}>()
const emit = defineEmits<{ changed: []; reassign: [] }>()
const open = ref(false), saving = ref(false), error = ref('')
const tagIds = ref<string[]>([]), matterIds = ref<string[]>([])
const canTag = computed(() => props.kind !== 'issue')
const canMatter = computed(() => props.kind !== 'matter')
const groups = computed(() => [
  { resource: 'points', key: 'pointIds', name: '点位', icon: 'i-lucide-map-pin', options: (props.detail?.matter.points ?? []).map(p => ({ value: p.id, label: p.name })) },
  { resource: 'inspections', key: 'inspectionIds', name: '排查', icon: 'i-lucide-clipboard-check', options: (props.detail?.inspections ?? []).map(r => ({ value: r.id, label: r.pointName + ' · ' + r.date })) },
  { resource: 'activities', key: 'activityIds', name: '活动', icon: 'i-lucide-calendar-days', options: (props.detail?.activities ?? []).map(r => ({ value: r.id, label: r.name + ' · ' + r.date })) },
] as const)
const ids = reactive({ pointIds: [] as string[], inspectionIds: [] as string[], activityIds: [] as string[] })
const focus = ref('')
function edit(section = '') {
  error.value = ''
  tagIds.value = props.tags?.map(tag => tag.id) ?? []
  matterIds.value = props.matters?.map(matter => matter.id) ?? []
  for (const group of groups.value) ids[group.key] = group.options.map(o => o.value)
  focus.value = section
  open.value = true
}
async function save() {
  if (saving.value) return
  saving.value = true
  error.value = ''
  const route = props.kind === 'activity' ? 'activities' : props.kind + 's'
  try {
    const body = {
      tagIds: canTag.value ? tagIds.value : undefined,
      matterIds: canMatter.value ? matterIds.value : undefined,
      ...(props.kind === 'matter' ? ids : {}),
    }
    await $fetch('/api/' + route + '/' + props.id + '/relations', { method: 'PUT', body, retry: 0 })
    emit('changed')
    open.value = false
  } catch (cause) { error.value = errorMessage(cause) }
  finally { saving.value = false }
}
</script>
<template>
  <section class="panel">
    <div class="panel-head">
      <h2 class="section-title">{{ kind === 'issue' ? '关联事项' : '标签与关联' }}</h2>
      <UButton label="编辑关联" color="neutral" variant="link" @click="edit()" />
    </div>
    <div class="panel-body divide-y divide-[var(--divider)]">
      <div v-if="canTag" class="relation-line" aria-label="标签">
        <UIcon name="i-lucide-tags" /><TagBadges :tags="tags" />
        <UButton icon="i-lucide-plus" label="新增" aria-label="新增标签关联" variant="link" @click="edit('标签')" />
      </div>
      <div v-if="kind === 'inspection' || kind === 'activity'" class="relation-line" aria-label="点位">
        <UIcon name="i-lucide-map-pin" />
        <NuxtLink v-if="pointId" class="text-primary" :to="'/points/' + pointId">{{ pointName }}</NuxtLink>
        <UButton icon="i-lucide-map-pin" :label="pointId ? '更换关联点位' : '关联点位'" variant="link" @click="emit('reassign')" />
      </div>
      <div v-if="canMatter" class="relation-line" aria-label="事项">
        <UIcon name="i-lucide-inbox" /><MatterLinks :matters="matters ?? []" />
        <UButton icon="i-lucide-plus" label="新增" aria-label="新增事项关联" variant="link" @click="edit('事项')" />
      </div>
      <template v-if="detail">
        <div v-for="group in groups" :key="group.key" class="relation-line" :aria-label="group.name">
          <UIcon :name="group.icon" />
          <NuxtLink v-for="item in group.options" :key="item.value" class="filter-chip" :to="'/' + group.resource + '/' + item.value">{{ item.label }}</NuxtLink>
          <UButton icon="i-lucide-plus" label="新增" :aria-label="'新增' + group.name + '关联'" :title="'新增' + group.name + '关联'" variant="link" @click="edit(group.name)" />
        </div>
        <NuxtLink v-for="issue in detail.issues" :key="issue.id" :to="{ path: '/inspections/' + issue.inspectionId, query: { issue: issue.id } }" class="relation-line text-primary">
          <UIcon name="i-lucide-circle-alert" /><span>{{ issue.description }}</span>
        </NuxtLink>
      </template>
    </div>
  </section>
  <UModal v-model:open="open" title="编辑关联" :dismissible="!saving" :close="!saving">
    <template #body>
      <div class="flex flex-col gap-3">
        <UAlert v-if="error" role="alert" :description="error" color="error" class="order-first" />
        <UFormField v-if="canTag" label="标签" :class="{ 'order-first': focus === '标签' }"><TagPicker v-model="tagIds" :disabled="saving" /></UFormField>
        <UFormField v-if="canMatter" label="关联事项" :class="{ 'order-first': focus === '事项' }">
          <MatterPicker v-model="matterIds" :selected="matters" :disabled="saving" />
          <UButton v-if="kind === 'point'" :to="{ path: '/matters/new', query: { pointId: id } }" label="登记事项" variant="link" />
        </UFormField>
        <template v-if="detail">
          <UFormField v-for="group in groups" :key="group.key" :label="'关联' + group.name" :class="{ 'order-first': focus === group.name }">
            <RelationPicker v-model="ids[group.key]" :resource="group.resource" :label="'关联' + group.name" :selected="group.options" :disabled="saving" />
            <UButton v-if="group.resource !== 'points'" variant="link" :label="'新建' + group.name"
              :to="{ path: '/' + group.resource + '/new', query: { matterId: id, pointId: ids.pointIds.length === 1 ? ids.pointIds[0] : undefined } }" />
          </UFormField>
        </template>
      </div>
    </template>
    <template #footer><UButton label="取消" color="neutral" variant="outline" :disabled="saving" @click="open = false" /><UButton label="保存" :loading="saving" @click="save" /></template>
  </UModal>
</template>
<style scoped>
.relation-line { display:flex; align-items:center; flex-wrap:wrap; gap:8px; padding-block:4px; font-size:14px; overflow-wrap:anywhere }
.relation-line > :first-child { flex:none; color:var(--ui-text-muted); width:16px; height:16px }
.relation-line > button { margin-left:auto }
.relation-line > :deep(.filter-chip) { max-width:100%; white-space:normal }
</style>
