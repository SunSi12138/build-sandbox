<script setup lang="ts">
import type { PageDto } from '~/types/api'
import { errorMessage } from '~/utils/format'

type Option = { value: string; label: string }
type Row = { id: string; name?: string; pointName?: string; date?: string; address?: string; inspector?: string }
const emit = defineEmits<{ selection: [items: Option[]] }>()
const model = defineModel<string[]>({ required: true })
const props = defineProps<{ resource: 'points' | 'inspections' | 'activities'; label: string; selected: Option[]; disabled: boolean }>()
const search = ref(''), error = ref(''), loading = ref(false), page = ref(1), more = ref(false)
const selected = ref([...props.selected]), results = ref<Option[]>([])
const items = computed(() => [...new Map([...selected.value, ...results.value].map(item => [item.value, item])).values()])
watch(model, ids => {
  selected.value = items.value.filter(item => ids.includes(item.value))
  emit('selection', selected.value)
}, { deep: true })
const requests = useLatestRequest()
let timer: ReturnType<typeof setTimeout> | undefined
async function load(next: number) {
  const request = requests.start()
  loading.value = true
  error.value = ''
  try {
    const data = await $fetch<PageDto<Row>>('/api/' + props.resource, { signal: request.signal, query: {
      q: search.value.trim() || undefined, page: next, pageSize: 30,
      ...(props.resource === 'points' ? { temporary: 'all', disabled: 'all' } : {}),
    } })
    if (!request.isCurrent()) return
    const options = data.items.map(row => ({ value: row.id, label: [row.name || row.pointName, row.date, row.inspector || row.address].filter(Boolean).join(' · ') }))
    results.value = next === 1 ? options : [...results.value, ...options]
    page.value = next
    more.value = results.value.length < data.total
  } catch (cause) { if (request.isCurrent()) error.value = errorMessage(cause) }
  finally { if (request.isCurrent()) loading.value = false }
}
watch(search, () => {
  requests.cancel()
  clearTimeout(timer)
  more.value = false
  timer = setTimeout(() => load(1), 220)
})
onMounted(() => load(1))
onBeforeUnmount(() => clearTimeout(timer))
</script>
<template>
  <div>
    <USelectMenu v-model="model" v-model:search-term="search" :aria-label="label" :items="items" value-key="value" multiple
      ignore-filter :loading="loading" :disabled="disabled" :placeholder="'选择' + label" class="w-full"
      :search-input="{ placeholder: '输入关键词搜索' }">
      <template #content-bottom><UButton v-if="more" block variant="link" label="加载更多" :disabled="loading" @click.stop="load(page + 1)" /></template>
    </USelectMenu>
    <p v-if="error" role="alert" class="text-xs text-error">{{ error }}</p>
  </div>
</template>
