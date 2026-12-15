<script setup lang="ts">
import { errorMessage } from '~/utils/format'

interface PlaceFile { id: string; name: string; size: number; uploadedAt: string }
const props = defineProps<{ pointId: string }>()
const endpoint = computed(() => '/api/points/' + props.pointId + '/attachments')
const files = ref<PlaceFile[]>([])
const picker = ref<HTMLInputElement>()
const error = ref('')
const busy = ref(false)
let generation = 0
async function load() {
  const current = ++generation
  files.value = []
  busy.value = true
  error.value = ''
  try {
    const result = await $fetch<PlaceFile[]>(endpoint.value)
    if (current === generation) files.value = result
  } catch (e) { if (current === generation) error.value = errorMessage(e) }
  finally { if (current === generation) busy.value = false }
}
async function upload() {
  const selected = Array.from(picker.value?.files ?? [])
  if (!selected.length || busy.value) return
  if (picker.value) picker.value.value = ''
  const current = generation
  const url = endpoint.value
  busy.value = true
  error.value = ''
  for (const file of selected) {
    if (current !== generation) return
    try {
      if (!file.size || file.size > 10485760) throw new Error('文件为空或超过 10 MB')
      const saved = await $fetch<PlaceFile>(url, {
        method: 'POST', query: { name: file.name }, body: file, retry: 0,
        headers: { 'Content-Type': 'application/octet-stream' }
      })
      if (current === generation) files.value.unshift(saved)
    } catch (e) { if (current === generation) error.value += file.name + '：' + errorMessage(e) + ' ' }
  }
  if (current === generation) busy.value = false
}
async function remove(file: PlaceFile) {
  if (busy.value || !window.confirm('确定删除场所附件“' + file.name + '”？此操作无法撤销。')) return
  const current = generation
  busy.value = true
  error.value = ''
  try {
    await $fetch(endpoint.value + '/' + file.id, { method: 'DELETE', query: { confirm: true }, retry: 0 })
    if (current === generation) files.value = files.value.filter(item => item.id !== file.id)
  } catch (e) { if (current === generation) error.value = errorMessage(e) }
  finally { if (current === generation) busy.value = false }
}
onMounted(load)
watch(endpoint, load)
onBeforeUnmount(() => { generation++ })
</script>
<template>
  <section class="panel">
    <header class="panel-header flex items-center justify-between gap-2">
      <h2 class="section-title">档案附件</h2>
      <input ref="picker" type="file" class="hidden" multiple accept=".pdf,.docx,.xlsx,.txt,.jpg,.jpeg,.png" @change="upload">
      <UButton icon="i-lucide-upload" label="上传附件" variant="outline" size="sm" :loading="busy" @click="picker?.click()" />
    </header>
    <div class="panel-body space-y-3">
      <p class="text-sm text-muted">支持 PDF、DOCX、XLSX、TXT、JPG 和 PNG，每个文件最多 10 MB。附件随完整备份保存。</p>
      <UAlert v-if="error" color="error" :description="error"><template #actions><UButton :disabled="busy" @click="load">重新读取</UButton></template></UAlert>
      <div v-for="file in files" :key="file.id" class="flex items-center justify-between gap-3">
        <a class="min-w-0 break-all text-primary" :href="endpoint + '/' + file.id" :download="file.name">
          <UIcon name="i-lucide-download" /> {{ file.name }}
          <span class="block text-xs text-muted">{{ Math.ceil(file.size/1024) }} KB · {{ file.uploadedAt.replace('T',' ') }}</span>
        </a>
        <UButton icon="i-lucide-trash-2" color="error" variant="ghost" :aria-label="'删除附件 ' + file.name" title="删除附件" :disabled="busy" @click="remove(file)" />
      </div>
    </div>
  </section>
</template>
