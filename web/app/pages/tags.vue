<script setup lang="ts">
const tabLocations = useState<Record<string,string>>('tabLocations', () => ({}))
import { errorMessage, queryText } from '~/utils/format'
type Entry = { kind: 'point'|'inspection'|'campaign'|'issue'|'use'; id: string; name: string; parentId: string }
const labels = { point: '场所', inspection: '检查', campaign: '整治', issue: '问题', use: '使用记录' }
const route = useRoute()
const { field } = useQueryFilters()
const search = field('q')
const selected = computed(() => queryText(route.query.tagId))
const tags = ref<{ id: string; name: string }[]>([])
const matches = computed(() => tags.value.filter(t => t.name.toLowerCase().includes(search.value.trim().toLowerCase())))
const records = ref<Entry[]>([])
const error = ref('')
const loading = ref(false)
let generation = 0
async function refresh() {
  const version = ++generation
  error.value = ''
  loading.value = true
  records.value = []
  try {
    const [all, rows] = await Promise.all([
      $fetch<typeof tags.value>('/api/tags'),
      selected.value ? $fetch<Entry[]>('/api/tags/' + encodeURIComponent(selected.value) + '/records') : []
    ])
    if (version === generation) { tags.value = all; records.value = rows }
  } catch (e) { if (version === generation) error.value = errorMessage(e) }
  finally { if (version === generation) loading.value = false }
}
function link(item: Entry) {
  const group = { point: 'points', use: 'points', campaign: 'campaigns', inspection: 'inspections', issue: 'inspections' }[item.kind]
  const id = item.kind === 'issue' || item.kind === 'use' ? item.parentId : item.id
  return { path: '/' + group + '/' + id, query: { returnTo: route.fullPath, [item.kind === 'issue' ? 'issue' : item.kind + 'Id']: item.id } }
}
onMounted(refresh)
watch(selected, refresh)
</script>
<template>
  <div class="space-y-4">
    <PageHeader title="标签与关联" :back="tabLocations['/settings'] ?? '/settings'" centered />
    <section class="panel panel-body space-y-3">
      <UInput v-model="search" class="w-full" aria-label="搜索标签" placeholder="搜索标签" icon="i-lucide-search" />
      <div class="flex flex-wrap gap-2">
        <UButton v-for="t in matches" :key="t.id" :label="t.name" :variant="t.id === selected ? 'solid' : 'outline'" :to="{path:'/tags',query:{...route.query,tagId:t.id}}" />
        <p v-if="!loading && !matches.length" class="text-muted">{{ tags.length ? '没有匹配的标签' : '可从场所、使用记录、检查、问题和整治详情创建标签。' }}</p>
      </div>
    </section>
    <UAlert v-if="error" color="error" :description="error"><template #actions><UButton @click="refresh">重试</UButton></template></UAlert>
    <p v-else-if="loading">正在读取关联记录…</p>
    <section v-else-if="selected" class="panel panel-body">
      <h2 class="section-title">{{ tags.find(t => t.id === selected)?.name }} · 关联 {{ records.length }} 条</h2>
      <NuxtLink v-for="item in records" :key="item.kind+item.id" :to="link(item)" class="flex items-center gap-3 py-3 border-b border-default hover:text-primary">
        <UBadge variant="subtle">{{ labels[item.kind] }}</UBadge><span class="min-w-0 break-words">{{ item.name }}</span>
        <UIcon name="i-lucide-chevron-right" class="ml-auto shrink-0" />
      </NuxtLink>
    </section>
  </div>
</template>
