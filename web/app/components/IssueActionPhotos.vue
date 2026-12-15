<script setup lang="ts">
import type { InspectionDetailDto, IssueActionDto } from '~/types/api'
import { photoContext } from '~/utils/photoPairs'

const props = defineProps<{ detail: InspectionDetailDto; issueId: string; action: IssueActionDto }>()
const context = computed(() => photoContext(props.detail, props.issueId, props.action.id))
const label = computed(() => props.action.kind === 'review' ? '复查' : '整改后')
const rows = computed(() => context.value.sites.flatMap((site, index) => {
  const photo = props.action.photos.find(item => item.sitePhotoId === site.id)
  if (!photo) return []
  const after = props.action.kind === 'review' ? context.value.feedback.filter(item => item.sitePhotoId === site.id) : []
  return [{ index, site, after, photo }]
}))
const extras = computed(() => props.action.photos.filter(photo => !rows.value.some(row => row.photo.id === photo.id)))
</script>
<template>
  <div class="space-y-2">
    <div v-for="row in rows" :key="row.site.id" class="grid grid-flow-col auto-cols-fr gap-2">
      <div>
        <p class="text-xs text-muted">整改前 {{ row.index + 1 }}</p>
        <IssuePhotos :photos="[row.site]" label="整改前" />
      </div>
      <div v-if="row.after.length">
        <p class="text-xs text-muted">整改后 {{ row.index + 1 }}</p>
        <IssuePhotos :photos="row.after" label="整改后" />
      </div>
      <div>
        <p class="text-xs text-muted">{{ label }} {{ row.index + 1 }}</p>
        <IssuePhotos :photos="[row.photo]" :label="label" />
      </div>
    </div>
    <div v-if="extras.length">
      <p class="text-xs text-muted">{{ label }}补充照片</p>
      <IssuePhotos :photos="extras" :label="label + '补充'" />
    </div>
  </div>
</template>
