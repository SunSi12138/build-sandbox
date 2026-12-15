<script setup lang="ts">
import { errorMessage } from '~/utils/format'

interface Tag { id: string; name: string }
interface TagSelection { tags: Tag[]; revision: number }

const props = defineProps<{
  kind: 'point' | 'inspection' | 'campaign' | 'issue' | 'use'
  recordId: string
  readonly?: boolean
}>()
const endpoint = computed(() => `/api/tags/${props.kind}/${props.recordId}`)
const selection = ref<TagSelection | null>(null)
const options = ref<Tag[]>([])
const selected = ref<string[]>([])
const loading = ref(false)
const error = ref('')
const open = ref(false)
const preparing = ref(false)
const saving = ref(false)
const modalError = ref('')
const search = ref('')
const query = computed(() => search.value.trim().toLowerCase())
const matches = computed(() => options.value.filter(tag => tag.name.toLowerCase().includes(query.value)))
const canCreate = computed(() => query.value && !options.value.some(tag => tag.name.toLowerCase() === query.value))
const toast = useToast()

async function load() {
  const path = endpoint.value
  error.value = ''
  loading.value = true
  try {
    const result = await $fetch<TagSelection>(path)
    if (endpoint.value === path) selection.value = result
  } catch (e) {
    if (endpoint.value === path) error.value = errorMessage(e)
  } finally {
    if (endpoint.value === path) loading.value = false
  }
}

async function edit() {
  const path = endpoint.value
  open.value = true
  preparing.value = true
  modalError.value = ''
  search.value = ''
  try {
    const [all, current] = await Promise.all([$fetch<Tag[]>('/api/tags'), $fetch<TagSelection>(path)])
    if (endpoint.value !== path) return
    options.value = all
    selection.value = current
    selected.value = current.tags.map(tag => tag.id)
  } catch (e) {
    if (endpoint.value === path) modalError.value = errorMessage(e)
  } finally {
    if (endpoint.value === path) preparing.value = false
  }
}

function toggle(id: string) {
  selected.value = selected.value.includes(id)
    ? selected.value.filter(item => item !== id)
    : [...selected.value, id]
}

async function createTag() {
  if (!canCreate.value || saving.value) return
  saving.value = true
  modalError.value = ''
  try {
    const tag = await $fetch<Tag>('/api/tags', { method: 'POST', body: { name: search.value.trim() }, retry: 0 })
    if (!options.value.some(item => item.id === tag.id)) options.value.unshift(tag)
    if (!selected.value.includes(tag.id)) selected.value.push(tag.id)
    search.value = ''
  } catch (e) {
    modalError.value = errorMessage(e)
  } finally {
    saving.value = false
  }
}

async function save() {
  if (!selection.value || saving.value || preparing.value) return
  const path = endpoint.value
  saving.value = true
  modalError.value = ''
  try {
    const result = await $fetch<TagSelection>(path, {
      method: 'PUT', body: { tagIds: selected.value, revision: selection.value.revision }, retry: 0,
    })
    if (endpoint.value === path) {
      selection.value = result
      open.value = false
      toast.add({ title: '已保存标签关联', color: 'success', duration: 2000 })
    }
  } catch (e) {
    if (endpoint.value === path) modalError.value = errorMessage(e)
  } finally {
    saving.value = false
  }
}

watch(endpoint, () => {
  open.value = false
  selection.value = null
  void load()
}, { immediate: true })
</script>

<template>
  <section class="panel" :data-testid="`tags-${kind}`">
    <div class="panel-head">
      <h2 class="section-title">标签与关联</h2>
      <UButton v-if="!readonly" label="编辑关联" icon="i-lucide-pencil" variant="link" :disabled="!selection" @click="edit" />
    </div>
    <div class="panel-body space-y-3">
      <div class="flex flex-wrap items-center gap-2">
        <span v-if="loading" class="text-sm text-muted">正在读取标签…</span>
        <template v-else-if="error">
          <span class="text-sm text-error">{{ error }}</span>
          <UButton variant="link" label="重试" @click="load" />
        </template>
        <template v-else>
          <NuxtLink v-for="tag in selection?.tags" :key="tag.id"
            class="rounded bg-primary/10 px-2 py-1 text-sm text-primary break-all hover:underline"
            :to="{ path: '/tags', query: { tagId: tag.id } }">{{ tag.name }}</NuxtLink>
          <UButton v-if="!readonly" label="添加标签" icon="i-lucide-plus" variant="outline" size="sm" @click="edit" />
          <span v-else-if="!selection?.tags.length" class="text-sm text-muted">暂无标签</span>
        </template>
      </div>
      <slot />
    </div>
    <UModal v-model:open="open" title="编辑关联" :dismissible="!saving && !preparing" :close="!saving && !preparing">
      <template #body>
        <div class="space-y-3">
          <p v-if="preparing" class="text-muted">正在读取标签…</p>
          <template v-else-if="modalError">
            <UAlert :description="modalError" color="error" />
            <UButton label="重新读取标签" variant="outline" @click="edit" />
          </template>
          <template v-else>
            <UInput v-model="search" aria-label="搜索或新建标签" placeholder="搜索或新建标签" class="w-full" :disabled="saving" />
            <UButton v-if="canCreate" label="新建标签并选中" icon="i-lucide-plus" variant="outline" :disabled="saving" @click="createTag" />
            <p v-if="!matches.length" class="text-sm text-muted">{{ search.trim() ? '没有匹配的标签' : '暂无标签，输入名称即可新建' }}</p>
            <div class="max-h-60 overflow-y-auto space-y-2">
              <UCheckbox v-for="tag in matches" :key="tag.id" :label="tag.name" :disabled="saving"
                :model-value="selected.includes(tag.id)" @update:model-value="toggle(tag.id)" />
            </div>
            <p class="text-sm text-muted">已选 {{ selected.length }} 个标签。保存后更新本条记录的关联。</p>
          </template>
        </div>
      </template>
      <template #footer>
        <UButton label="取消" color="neutral" variant="outline" :disabled="saving || preparing" @click="open = false" />
        <UButton label="保存关联" :disabled="preparing || !!modalError" :loading="saving" @click="save" />
      </template>
    </UModal>
  </section>
</template>
