<script setup lang="ts">
import type { CampaignDetailDto } from '~/types/api'
import { errorMessage, queryText } from '~/utils/format'
import { detailReturn } from '~/utils/detailNavigation'
definePageMeta({ formPage: true })
const route = useRoute()
const id = computed(() => queryText(route.query.edit))
const detail = ref<CampaignDetailDto | null>(null), loading = ref(false), error = ref('')
const origin = computed(() => detailReturn(queryText(route.query.returnTo), '/campaigns'))
const back = computed(() => id.value ? `/campaigns/${id.value}?returnTo=${encodeURIComponent(origin.value)}` : origin.value)
const title = computed(() => id.value ? '编辑整治' : '新增整治')
useHead({ title: () => `${title.value} · 社区管理` })
async function load() {
  loading.value = true; error.value = ''
  try { detail.value = id.value ? await $fetch<CampaignDetailDto>(`/api/campaigns/${id.value}`) : null }
  catch (value) { error.value = errorMessage(value) }
  finally { loading.value = false }
}
watch(id, load, { immediate: true })
async function saved(value: CampaignDetailDto) { await navigateTo({ path: `/campaigns/${value.campaign.id}`, query: { returnTo: origin.value } }) }
</script>
<template><div class="page-stack"><PageHeader :title="title" :back="back" centered /><PageState :loading="loading" :error="error" @retry="load"><CampaignEditor :key="id || 'new'" :initial="detail" @saved="saved" /></PageState></div></template>
