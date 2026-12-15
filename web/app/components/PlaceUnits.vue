<script setup lang="ts">
import type { PhotoUploadDto } from '~/types/api'
import type { UnitData } from '~/types/community'
import { errorMessage } from '~/utils/format'
import { parentCandidates, unitPaths, type UnitRecord } from '~/utils/placeUnits'

const props = defineProps<{ pointId: string; readonly?: boolean }>()
const units = defineModel<UnitRecord[]>('units', { required: true })
const { bootstrap } = useAppData()
const toast = useToast()
const loading = ref(false)
const error = ref('')
const editError = ref('')
const includeArchived = ref(false)
const current = ref<UnitRecord | null>(null)
const historyId = ref('')
const historyOpen = ref(false)
const open = ref(false)
const busy = ref(false)
const uploading = ref(false)
const uploadFailed = ref(false)
const name = ref('')
const draft = ref<UnitData>({ floor: '', area: '', notes: '' })
const archived = ref(false)
const original = ref('')
const photos = computed<PhotoUploadDto[]>({
  get: () => (draft.value.photoIds ?? []).map(id => ({ id, width: 1, height: 1 })),
  set: list => { draft.value.photoIds = list.map(photo => photo.id) },
})
const paths = computed(() => unitPaths(units.value))
const visible = computed(() => units.value
  .filter(item => includeArchived.value || !item.archived)
  .sort((a, b) => (paths.value.get(a.id) ?? '').localeCompare(paths.value.get(b.id) ?? '', 'zh', { numeric: true })))
const parent = computed({
  get: () => draft.value.parentUnitId || '__root',
  set: (value: string) => { draft.value.parentUnitId = value === '__root' ? '' : value },
})
const candidates = computed(() => [
  { value: '__root', label: '直接属于本场所' },
  ...parentCandidates(units.value, current.value?.id).map(item => ({ value: item.id, label: paths.value.get(item.id) ?? item.name })),
])
const snapshot = () => JSON.stringify([name.value, draft.value, archived.value])

async function load() {
  const pointId = props.pointId
  loading.value = true
  error.value = ''
  try {
    const rows = await $fetch<UnitRecord[]>('/api/records/unit', { query: { parentId: pointId, all: true } })
    if (props.pointId === pointId) units.value = rows
  } catch (e) {
    if (props.pointId === pointId) error.value = errorMessage(e)
  } finally {
    if (props.pointId === pointId) loading.value = false
  }
}

function edit(item: UnitRecord | null) {
  current.value = item
  draft.value = item ? structuredClone(toRaw(item.data)) : { floor: '', area: '', notes: '', photoIds: [] }
  name.value = item?.name ?? ''
  archived.value = item?.archived ?? false
  original.value = snapshot()
  editError.value = ''
  uploading.value = false
  uploadFailed.value = false
  open.value = true
}

function close() {
  if (busy.value || uploading.value) return
  if (snapshot() !== original.value && !window.confirm('单元资料尚未保存，放弃修改吗？')) return
  open.value = false
}

async function save() {
  if (busy.value || uploading.value || uploadFailed.value || !name.value.trim()) return
  const item = current.value
  const pointId = props.pointId
  busy.value = true
  editError.value = ''
  try {
    const value = await $fetch<UnitRecord>(item ? `/api/records/unit/${item.id}` : '/api/records/unit', {
      method: item ? 'PUT' : 'POST',
      body: { parentId: pointId, name: name.value.trim(), data: draft.value, archived: archived.value, revision: item?.revision ?? 0 },
      retry: 0,
    })
    if (pointId !== props.pointId) return
    units.value = [value, ...units.value.filter(record => record.id !== value.id)]
    open.value = false
    toast.add({ title: '单元资料已保存', color: 'success', duration: 2000 })
  } catch (e) {
    editError.value = errorMessage(e)
  } finally {
    busy.value = false
  }
}

watch(() => props.pointId, () => {
  units.value = []
  open.value = false
  historyOpen.value = false
  void load()
}, { immediate: true })
</script>

<template>
  <section class="panel" data-testid="place-units">
    <div class="panel-head">
      <h2 class="section-title">场所单元</h2>
      <UButton v-if="!readonly" label="新增单元" icon="i-lucide-plus" variant="link" :disabled="loading || !!error" @click="edit(null)" />
    </div>
    <div v-if="error" class="panel-body">
      <UAlert :description="error" color="error" />
      <UButton label="重新加载" variant="link" @click="load" />
    </div>
    <div v-else-if="loading" class="panel-body text-muted">正在读取单元…</div>
    <template v-else>
      <UCheckbox v-if="units.some(item => item.archived)" v-model="includeArchived" label="包括已停用单元" class="px-4 pt-3" />
      <div v-for="item in visible" :key="item.id" class="list-row">
        <div class="row-body">
          <p class="break-all font-medium">{{ paths.get(item.id) }}</p>
          <p class="text-sm text-muted">{{ [item.data.floor, item.data.area && item.data.area + ' ㎡',
            item.data.photoIds?.length && item.data.photoIds.length + ' 张照片', item.archived && '已停用'].filter(Boolean).join(' · ') }}</p>
          <p v-if="item.data.notes" class="text-sm break-all whitespace-pre-wrap">{{ item.data.notes }}</p>
        </div>
        <DetailAction label="变更记录" icon="i-lucide-clock-3" @click="historyId = item.id; historyOpen = true" />
        <DetailAction v-if="!readonly" label="编辑单元" icon="i-lucide-pencil" @click="edit(item)" />
      </div>
      <EmptyState v-if="!visible.length" title="暂无在用楼层、房间或分区" />
    </template>
    <RecordHistory v-model:open="historyOpen" :record-id="historyId" :unit-names="paths" />
    <USlideover :open="open" :title="current ? '编辑单元' : '新增单元'" :dismissible="!busy && !uploading"
      :close="!busy && !uploading" :ui="{ content: 'w-full max-w-[500px]' }" @update:open="value => { if (!value) close() }">
      <template #body>
        <div v-if="open" class="space-y-3">
          <UFormField label="单元名称" required>
            <UInput v-model="name" placeholder="如 1 号楼、2 层、201 室" class="w-full" :disabled="busy" />
          </UFormField>
          <UFormField label="上级单元"><USelect v-model="parent" :items="candidates" class="w-full" :disabled="busy" /></UFormField>
          <div class="field-grid">
            <UFormField label="楼层"><UInput v-model="draft.floor" class="w-full" :disabled="busy" /></UFormField>
            <UFormField label="面积（㎡）"><UInput v-model="draft.area" inputmode="decimal" class="w-full" :disabled="busy" /></UFormField>
          </div>
          <UFormField label="备注"><UTextarea v-model="draft.notes" class="w-full" :disabled="busy" /></UFormField>
          <UFormField label="单元照片">
            <PhotoUploader v-model="photos" phase="point" :max="20" deferred-removal :quality="bootstrap?.settings.jpegQuality"
              :disabled="busy" @busy="uploading = $event" @failed="uploadFailed = $event" />
          </UFormField>
          <UCheckbox v-if="current" v-model="archived" label="停用此单元" :disabled="busy" />
          <p v-if="archived" class="text-sm text-muted">停用前需先处理在用的下级单元和使用记录。历史记录仍会保留。</p>
          <UAlert v-if="editError" :description="editError" color="error" />
        </div>
      </template>
      <template #footer>
        <UButton label="取消" color="neutral" variant="outline" :disabled="busy || uploading" @click="close" />
        <UButton label="保存单元" :loading="busy" :disabled="!name.trim() || uploading || uploadFailed" @click="save" />
      </template>
    </USlideover>
  </section>
</template>
