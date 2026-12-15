<script setup lang="ts">
import type { PhotoDto, PhotoUploadDto } from '~/types/api'
const props = defineProps<{
  modelValue: PhotoUploadDto[]
  sites: PhotoDto[]
  feedback: PhotoDto[]
  phase: 'after' | 'review'
  quality?: number
  disabled: boolean
}>()
const emit = defineEmits<{
  'update:modelValue': [photos: PhotoUploadDto[]]
  busy: [value: boolean]
  failed: [value: boolean]
}>()
const label = computed(() => props.phase === 'after' ? '整改后' : '复查')
const originals = computed(() => props.sites.filter(p => p.phase === 'site'))
const pending = new Set<string>(), failures = new Set<string>()
function track(key: string, value: boolean, type: 'busy' | 'failed') {
  const set = type === 'busy' ? pending : failures
  if (value) set.add(key)
  else set.delete(key)
  if (type === 'busy') emit('busy', set.size > 0)
  else emit('failed', set.size > 0)
}
// Merge concurrent completions before the next parent render.
let current = props.modelValue
watch(() => props.modelValue, value => { current = value }, { flush: 'sync' })
function update(site: string, photos: PhotoUploadDto[]) {
  const rest = current.filter(photo => (photo.sitePhotoId || '') !== site)
  current = [...rest, ...photos.map(photo => ({ ...photo, sitePhotoId: site || null }))]
  emit('update:modelValue', current)
}
const extras = computed(() => props.modelValue.filter(photo => !photo.sitePhotoId))
</script>
<template>
  <div class="space-y-3">
    <p v-if="modelValue.length > 100" role="alert" class="text-sm text-error">每次办理最多上传 100 张照片，请移除多余照片。</p>
    <div v-for="(site, index) in originals" :key="site.id" class="photo-pair" role="group" :aria-label="`整改前 ${index + 1} 对应的${label}照片`" data-testid="photo-pair" :data-site-id="site.id">
      <div class="space-y-1">
        <p class="text-xs text-muted">整改前 {{ index + 1 }}</p>
        <IssuePhotos :photos="[site]" label="整改前" />
        <template v-if="phase === 'review' && feedback.some(p => p.sitePhotoId === site.id)">
          <p class="text-xs text-muted">整改后</p>
          <IssuePhotos :photos="feedback.filter(p => p.sitePhotoId === site.id)" label="整改后" />
        </template>
      </div>
      <div class="min-w-0 space-y-1">
        <p class="text-xs text-muted">{{ label }} {{ index + 1 }}（选填）</p>
        <PhotoUploader :model-value="modelValue.filter(p => p.sitePhotoId === site.id)" :phase="phase" :quality="quality" :max="1"
          :disabled="disabled || modelValue.length >= 100 && !modelValue.some(p => p.sitePhotoId === site.id)"
          @update:model-value="update(site.id, $event)" @busy="track(site.id, $event, 'busy')" @failed="track(site.id, $event, 'failed')" />
      </div>
    </div>
    <div v-if="phase === 'review' && feedback.some(photo => !photo.sitePhotoId)" class="space-y-1">
      <p class="text-xs text-muted">整改后补充照片</p>
      <IssuePhotos :photos="feedback.filter(photo => !photo.sitePhotoId)" label="整改后补充" />
    </div>
    <div data-testid="extra-photos" role="group" aria-label="补充照片" class="space-y-1">
      <p class="text-sm">补充照片（不配对，可多选）</p>
      <PhotoUploader :model-value="extras" :phase="phase" :quality="quality" :disabled="disabled"
        :max="100 - modelValue.length + extras.length"
        @update:model-value="update('', $event)" @busy="track('', $event, 'busy')" @failed="track('', $event, 'failed')" />
    </div>
  </div>
</template>
<style scoped>
.photo-pair { display:grid; grid-template-columns:minmax(0, 1fr) minmax(0, 1.45fr); gap:12px; padding-block:10px; border-bottom:1px solid var(--divider) }
.photo-pair :deep(.photo-grid) { grid-template-columns:minmax(0, 132px) }
.photo-pair :deep(.flex.items-center) { flex-wrap:wrap }
</style>
