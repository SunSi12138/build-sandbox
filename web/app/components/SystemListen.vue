<script setup lang="ts">
import type { ListenUpdateResponse, SystemInfoResponse } from '~/types/api'
import { errorMessage } from '~/utils/format'
import qrcode from 'qrcode-generator'
const toast = useToast()
const emit = defineEmits<{ applied: [addresses: string[]] }>()
const info = ref<SystemInfoResponse | null>(null), open = ref(false), selected = ref<string[]>([])
const loading = ref(false), applying = ref(false), error = ref(''), showOther = ref(false), warningOpen = ref(false)
const newAddresses = ref<string[]>([])
const qrOpen = ref(false), qrAddress = ref('')
function isLanAddress(address: string) {
  try {
    const url = new URL(address)
    const host = url.hostname.toLowerCase()
    return url.protocol === 'http:' &&
      /^\d{1,3}(?:\.\d{1,3}){3}$/.test(host) &&
      host !== '0.0.0.0' && !host.startsWith('127.')
  } catch { return false }
}
function showQr(address: string) {
  if (!isLanAddress(address)) return
  qrAddress.value = address
  qrOpen.value = true
}
const qrCode = computed(() => {
  if (!isLanAddress(qrAddress.value)) return null
  // Bundled QR encoding runs entirely offline; no remote image API.
  const qr = qrcode(0, 'M')
  qr.addData(qrAddress.value)
  qr.make()
  const count = qr.getModuleCount()
  const modules: { x: number; y: number }[] = []
  for (let y = 0; y < count; y++)
    for (let x = 0; x < count; x++)
      if (qr.isDark(y, x)) modules.push({ x: x + 4, y: y + 4 })
  return { size: count + 8, modules }
})
let disposed = false
const localOnly = computed(() => !info.value?.listen.some(value => value !== '127.0.0.1' && value !== '::1'))
const label = computed(() => localOnly.value ? '仅本机' : `局域网 · ${info.value?.addresses.filter(url => !url.includes('localhost') && !url.includes('127.0.0.1')).length ?? 0}`)
const changed = computed(() => selected.value.slice().sort().join(',') !== info.value?.listen.slice().sort().join(','))
async function load() {
  loading.value = true; error.value = ''
  try { info.value = await $fetch<SystemInfoResponse>('/api/system'); selected.value = [...info.value.listen] }
  catch (value) { error.value = errorMessage(value) }
  finally { loading.value = false }
}
function toggle(address: string, checked: boolean | 'indeterminate') {
  if (address === '0.0.0.0' && checked === true) selected.value = ['0.0.0.0']
  else if (checked === true) selected.value = [...selected.value.filter(value => value !== '0.0.0.0'), address]
  else selected.value = selected.value.filter(value => value !== address)
}
function currentOriginSurvives(listen: string[]) {
  if (listen.includes('0.0.0.0')) return true
  const host = window.location.hostname.toLowerCase()
  return host === 'localhost' || host === '127.0.0.1' || host === '::1' || host === '[::1]'
    ? listen.includes('127.0.0.1')
    : listen.includes(host)
}
function switchToActiveAddress(url: string) {
  // Saving a LAN-only binding removes the localhost listener. Navigation
  // preserves the current Nuxt route and happens after the server restarts.
  const target = new URL(url, window.location.href)
  const current = new URL(window.location.href)
  window.location.assign(target.origin + current.pathname + current.search + current.hash)
}
function confirmApply() {
  if (selected.value.length === 1 && selected.value[0] !== '127.0.0.1' && selected.value[0] !== '0.0.0.0') warningOpen.value = true
  else void apply()
}
async function apply() {
  if (!selected.value.length || applying.value) return
  warningOpen.value = false; qrOpen.value = false; applying.value = true; error.value = ''; newAddresses.value = []
  try {
    const response = await $fetch<ListenUpdateResponse>('/api/system/listen', { method: 'PUT', body: { listen: selected.value }, retry: 0 })
    newAddresses.value = response.addresses
    // A custom hostname can resolve to localhost. Probe the current origin
    // after rebinding before deciding it is unusable; the name alone cannot
    // reliably tell whether Kestrel still accepts requests at that address.
    const expectedToSurvive = currentOriginSurvives(response.listen)
    const deadline = Date.now() + (expectedToSurvive ? 8000 : 2600)
    while (!disposed && Date.now() < deadline) {
      await new Promise(resolve => window.setTimeout(resolve, 400))
      try {
        await $fetch('/api/health', { retry: 0, timeout: 800 })
        const current = await $fetch<SystemInfoResponse>('/api/system', { retry: 0, timeout: 800 })
        if (current.lastError) { info.value = current; error.value = current.lastError; return }
        if (!current.switching && current.listen.slice().sort().join(',') === response.listen.slice().sort().join(',')) {
          info.value = current; emit('applied', current.addresses); selected.value = [...current.listen]; newAddresses.value = []; toast.add({ title: '已应用', color: 'success', duration: 2000 }); return
        }
      } catch { /* Rebinding briefly interrupts the current HTTP listener. */ }
    }
    if (!disposed && !expectedToSurvive) {
      switchToActiveAddress(response.localUrl)
      return
    }
    if (!disposed) error.value = '当前地址不可用，请打开下方地址'
  } catch (value) { error.value = errorMessage(value) }
  finally { applying.value = false }
}
function copy(value: string) {
  const input = document.createElement('textarea')
  input.value = value; input.style.position = 'fixed'; input.style.opacity = '0'; document.body.appendChild(input)
  input.select()
  try { if (!document.execCommand('copy')) throw new Error(); toast.add({ title: '已复制', duration: 2000 }) }
  catch { error.value = '复制失败，请选中地址复制' }
  finally { input.remove() }
}
watch(open, value => { if (value && !applying.value) void load() })
onMounted(load)
onBeforeUnmount(() => { disposed = true })
</script>
<template>
  <UPopover v-model:open="open" :content="{ align: 'end' }"><UButton icon="i-lucide-wifi" :label="applying ? '正在切换…' : label" trailing-icon="i-lucide-chevron-down" color="neutral" variant="outline" data-testid="listen-trigger" aria-label="访问设置" />
    <template #content><div class="w-80 max-w-[calc(100vw-24px)] space-y-2 p-3 compact">
      <h2 class="section-title">访问设置</h2>
      <USkeleton v-if="loading && !info" class="h-24 rounded" />
      <template v-if="info">
        <p v-if="!info.canConfigure" role="status" class="text-xs text-muted">请在运行程序的电脑上打开此地址修改监听设置。</p>
        <div class="check-row"><UCheckbox :model-value="selected.includes('127.0.0.1')" :disabled="applying || !info.canConfigure" label="仅本机" class="flex-1" @update:model-value="toggle('127.0.0.1', $event)" /><span class="text-xs text-muted">127.0.0.1</span></div>
        <div class="check-row"><UCheckbox :model-value="selected.includes('0.0.0.0')" :disabled="applying || !info.canConfigure" label="所有网卡" class="flex-1" @update:model-value="toggle('0.0.0.0', $event)" /><span class="text-xs text-muted">0.0.0.0</span></div>
        <h3 class="border-t border-[var(--divider)] pt-2 text-xs text-muted">指定网卡</h3>
        <div v-for="item in info.interfaces.filter(item => !item.other)" :key="item.address" class="check-row"><UCheckbox :model-value="selected.includes(item.address)" :disabled="applying || !info.canConfigure" :label="item.name" class="min-w-0 flex-1" @update:model-value="toggle(item.address, $event)" /><span class="ml-2 text-xs text-muted">{{ item.address }}</span></div>
        <UButton v-if="info.interfaces.some(item => item.other)" :disabled="!info.canConfigure" label="其他网卡" :trailing-icon="showOther ? 'i-lucide-chevron-up' : 'i-lucide-chevron-down'" color="neutral" variant="link" @click="showOther = !showOther" />
        <template v-if="showOther"><div v-for="item in info.interfaces.filter(item => item.other)" :key="item.address" class="check-row"><UCheckbox :model-value="selected.includes(item.address)" :disabled="applying" :label="item.name" class="min-w-0 flex-1" @update:model-value="toggle(item.address, $event)" /><span class="ml-2 text-xs text-muted">{{ item.address }}</span></div></template>
        <p v-for="address in info.unavailableSaved" :key="address" class="text-xs text-warning">已保存的 {{ address }} 当前不可用</p>
        <p v-if="!selected.length" class="text-xs text-error">至少选择一项</p>
        <div class="flex justify-end"><UButton label="应用" :loading="applying" :disabled="!info.canConfigure || applying || !selected.length || !changed" data-testid="listen-apply" @click="confirmApply" /></div>
      </template>
      <p v-if="error" role="alert" class="text-sm text-error">{{ error }}</p>
      <h3 class="border-t border-[var(--divider)] pt-2 text-xs text-muted">可访问地址</h3>
      <div v-for="address in newAddresses.length ? newAddresses : info?.addresses ?? []" :key="address" class="flex items-center gap-1"><a :href="address" class="min-w-0 flex-1 break-all text-xs text-primary">{{ address }}</a><UButton v-if="isLanAddress(address)" icon="i-lucide-qr-code" :aria-label="`显示 ${address} 的二维码`" title="扫码访问" color="neutral" variant="ghost" data-testid="listen-qr-button" @click="showQr(address)" /><UButton label="复制" color="neutral" variant="ghost" @click="copy(address)" /></div>
    </div></template>
  </UPopover>
  <UModal v-model:open="qrOpen" title="扫码访问" :ui="{ content: 'max-w-[360px]' }">
    <template #body>
      <div class="flex flex-col items-center gap-3 text-center" data-testid="listen-qr-dialog">
        <svg v-if="qrCode" class="block w-[240px] h-[240px] max-w-full" :viewBox="`0 0 ${qrCode.size} ${qrCode.size}`" role="img" :aria-label="`扫码打开 ${qrAddress}`" shape-rendering="crispEdges" xmlns="http://www.w3.org/2000/svg">
          <rect :width="qrCode.size" :height="qrCode.size" fill="white" />
          <rect v-for="cell in qrCode.modules" :key="`${cell.y}-${cell.x}`" :x="cell.x" :y="cell.y" width="1" height="1" fill="black" />
        </svg>
        <a :href="qrAddress" class="break-all text-sm text-primary">{{ qrAddress }}</a>
        <p class="text-xs text-muted">手机与电脑连接同一局域网后扫码访问</p>
      </div>
    </template>
  </UModal>
  <UModal v-model:open="warningOpen" title="应用访问设置？" description="本机也需改用所选地址访问"><template #footer><UButton label="取消" color="neutral" variant="outline" @click="warningOpen = false" /><UButton label="应用" @click="apply" /></template></UModal>
</template>
