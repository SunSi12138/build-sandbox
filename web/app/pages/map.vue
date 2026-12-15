<script setup lang="ts">
import type { MapState, MapFeature, GeoShape, CommunityRecord, UseData, PurposeData } from '~/types/community'
import type { PointDto, PointDetailDto, CommunityDto } from '~/types/api'
import { errorMessage } from '~/utils/format'
import type { SpatialResult, SpatialTool } from '~/utils/mapGeometry'
import { mapTopics, mapLegend, type MapTopic } from '~/utils/mapTopics'
import { gridDescendants } from '~/utils/gridTree'
const route=useRoute(),router=useRouter()
const listMode=computed(()=>route.query.view==='list')
function switchMode(mode:'map'|'list'){void router.replace({path:'/map',query:{...route.query,view:mode==='list'?'list':undefined,place:undefined}})}
const returnTo=computed(()=>selected.value?.kind==='point'?`/map?place=${selected.value.id}`:'/map')
const { bootstrap, load: loadBootstrap } = useAppData()
const { purposes, purpose } = usePurposeCatalog()
const mapState=ref<MapState>({layers:[],features:[]}),error=ref(''),query=useState('community-map-search',()=>''),loading=ref(false),mapLoaded=ref(false),mapReady=ref(false)
const localLayerVisibility=useState<Record<string,boolean>>('community-map-layer-visibility',()=>({}))
const selected=ref<MapFeature|null>(null),detail=ref<PointDetailDto|null>(null),uses=ref<CommunityRecord<UseData>[]>([])
const useId=ref(''),useOpen=ref(false),inspectionId=ref(''),mobilePane=ref('place'),showEnded=ref(false)
const pending=ref<GeoShape|null>(null),saving=ref(false),editor=ref(false),editingPoint=ref<PointDto|null>(null),filterOpen=ref(false),layerOpen=ref(false),searchResults=ref(false),gridEditor=ref(false),showGridBoundaries=ref(false)
const editingGrid=ref<CommunityDto|null>(null)
const loadDepth=useState<number>('community-map-depth',()=>0)
const topic = useState<MapTopic>('community-map-topic', () => 'base')
const topicLabel = computed(() => mapTopics.find(item => item.value === topic.value)?.label ?? '')
const legend = computed(() => mapLegend(topic.value, filtered.value))
const exportTitle = ref('')
const exportOpen=ref(false), exporting=ref(false), exportError=ref(''), exportProgress=ref(0),exportTotal=ref(0)
const exportAbort=shallowRef<AbortController|null>(null)
const exportScale=ref(2), exportPartitions=ref(2), exportMarkers=ref(true), exportGrids=ref(false), exportAll=ref(false)
const exportLayerIds=ref<string[]>([]), exportBaseSize=ref<[number,number]>([0,0])
const exportResolution=computed<[number,number]>(()=>[exportBaseSize.value[0]*exportScale.value,exportBaseSize.value[1]*exportScale.value])
function openExport(){exportTitle.value=topic.value==='base'?'社区地图':topicLabel.value;exportAll.value=false;exportMarkers.value=true;exportGrids.value=showGridBoundaries.value;exportLayerIds.value=mapState.value.layers.filter(x=>x.enabled).map(x=>x.id);exportBaseSize.value=canvas.value?.getExportSize()??[0,0];exportError.value='';exportOpen.value=true}
function toggleExportLayer(id:string,checked:boolean){exportLayerIds.value=checked?[...exportLayerIds.value,id]:exportLayerIds.value.filter(x=>x!==id)}
async function exportMap(){
  if(exporting.value)return
  const controller=new AbortController();exportAbort.value=controller;exporting.value=true;exportError.value=''
  exportProgress.value=0;exportTotal.value=Number(exportPartitions.value)**2
  try{
    await canvas.value?.exportImage({
      title:exportTitle.value.trim(),scale:Number(exportScale.value),partitions:Number(exportPartitions.value),
      layerIds:exportLayerIds.value,markers:exportMarkers.value,grids:exportGrids.value,
      signal:controller.signal,onProgress:(done,total)=>{exportProgress.value=done;exportTotal.value=total},
    })
    exportOpen.value=false
  }catch(e){exportError.value=errorMessage(e)}
  finally{exporting.value=false;exportAbort.value=null}
}
function cancelExport(){if(exporting.value)exportAbort.value?.abort();else exportOpen.value=false}
function toggleLayer(layer:MapState['layers'][number],checked:boolean){
  // Visibility in the map workspace is a per-client preference, not a
  // configuration edit that could overwrite someone else's path or style.
  localLayerVisibility.value={...localLayerVisibility.value,[layer.id]:checked}
  layer.enabled=checked
}
const filter=reactive(useState('community-map-filter',()=>({grid:'all',type:'all',purpose:'all',issues:false})).value)
const canvas=useTemplateRef('canvas'),usePanel=useTemplateRef('usePanel')
onBeforeRouteLeave(()=>mayLeaveMap())
onBeforeRouteUpdate((to,from)=>{
  if(to.query.view==='list'&&from.query.view!=='list')return mayLeaveMap()
  return to.query.place!==from.query.place||to.query.view!==from.query.view?mayLeaveUse():true
})
const editingTarget=ref<MapFeature|null>(null),sketching=ref(false)
function mayLeaveUse(){if(usePanel.value?.busy)return false;return !usePanel.value?.dirty||window.confirm('使用情况尚未保存，放弃修改吗？')}
function mayLeaveMap(){
  if(saving.value || !mayLeaveUse())return false
  if(pending.value||sketching.value||editingTarget.value){
    if(!window.confirm('地图位置或边界尚未保存，确定放弃草图吗？'))return false
    cancelGeometry()
  }
  return true
}
function closeUse(){if(mayLeaveUse()){useOpen.value=false;mobilePane.value='place'}}
const spatialPanel = useTemplateRef('spatialPanel')
const spatialOpen = ref(false)
const spatialTool = ref<SpatialTool | null>(null)
const spatialResult = shallowRef<SpatialResult | null>(null)
function clearSpatial() {
  spatialTool.value = null
  spatialResult.value = null
}
function resetSpatial() {
  if (spatialTool.value || spatialResult.value) canvas.value?.cancel()
  clearSpatial()
}
function closeSpatial() {
  resetSpatial()
  spatialOpen.value = false
}
function toggleSpatial() {
  if (spatialOpen.value) return closeSpatial()
  if (pending.value || sketching.value || editingTarget.value || !mayLeaveUse()) return
  if (selected.value) {
    clearPlaceSelection()
    void router.replace({ query: { ...route.query, place: undefined } })
  }
  filterOpen.value = layerOpen.value = searchResults.value = false
  canvas.value?.cancel()
  spatialOpen.value = true
}
const gridFeatures = computed(() => mapState.value.features.filter(item => item.kind === 'grid'))
async function inspectGrid(id: string) {
  filter.grid = id
  showGridBoundaries.value = true
  toggleSpatial()
  await nextTick()
  spatialPanel.value?.inspectGrid()
}
function startSpatial(kind: SpatialTool) {
  error.value = ''
  if (!canvas.value?.beginTool(kind)) {
    error.value = '请先完成或放弃地图上的标记。'
    return
  }
  spatialTool.value = kind
  spatialResult.value = null
}
function finishSpatial() {
  if (!canvas.value?.finishTool()) error.value = spatialTool.value === 'line' ? '测距至少需要两个点。' : '请至少标记三个点。'
}
function showSpatialResult(value: SpatialResult) {
  if (!spatialOpen.value || value.kind !== spatialTool.value) return
  error.value = ''
  spatialTool.value = null
  spatialResult.value = value
}
function beginDrawing(){closeSpatial();editingTarget.value=null;closePlace()}
function cancelGeometry(){canvas.value?.cancel();editingTarget.value=null}
const currentUse=computed(()=>uses.value.find(x=>x.id===useId.value)??null)
const shownUses=computed(()=>uses.value.filter(x=>showEnded.value||(!x.archived&&x.data.state!=='已结束')))
const pendingCoordinates=computed(()=>pending.value?.coordinates[0]?.join(',')??'')
const selectedGridIds=computed(()=>filter.grid==='all'?null:gridDescendants(bootstrap.value?.communities??[],filter.grid))
const boundaryTarget=computed(()=>selected.value?.kind==='grid'?selected.value.id:filter.grid==='all'?'':filter.grid)
const types=computed(()=>[{label:'全部场所形态',value:'all'},...(bootstrap.value?.pointTypes??[]).map(x=>({label:x.name,value:x.id}))])
const purposeOptions=computed(()=>[{label:'全部用途',value:'all'},...purposes.value.filter(x=>!x.archived).map(x=>({label:`${x.data.icon} ${x.name}`,value:x.id}))])
const searchTerm = computed(() => query.value.trim().toLowerCase())
const filtered = computed(() => mapState.value.features.filter(item => {
  if (item.disabled) return false
  if (item.kind === 'grid') return showGridBoundaries.value && (!selectedGridIds.value || selectedGridIds.value.has(item.id))
  if (selectedGridIds.value && !selectedGridIds.value.has(item.communityId)) return false
  if (filter.type !== 'all' && item.typeId !== filter.type) return false
  if (filter.purpose !== 'all' && !item.purposeIds?.includes(filter.purpose)) return false
  if (filter.issues && !item.openIssues) return false
  if (!searchTerm.value) return true
  return [item.name, item.address, item.contact, ...(item.uses ?? []).flatMap(u => [u.name, u.purposeName, u.contact])]
    .some(value => value?.toLowerCase().includes(searchTerm.value))
}))
function clearFilters() {
  Object.assign(filter, { grid: 'all', type: 'all', purpose: 'all', issues: false })
  query.value = ''
  searchResults.value = false
}
function searchChanged() {
  searchResults.value = true
  filterOpen.value = false
  layerOpen.value = false
}
const matches=computed(()=>filtered.value.filter(x=>x.kind==='point'))
const exportFeatures=computed(()=>exportAll.value?mapState.value.features:filtered.value)
const exportPointCount=computed(()=>exportFeatures.value.filter(x=>x.kind==='point'&&!x.disabled).length)
const focusPadding=computed(()=>typeof window!=='undefined'&&window.innerWidth>=1100?[90,60,60,Math.min(window.innerWidth*.42,430)]:[Math.min(190,window.innerHeight*.23),25,Math.round(window.innerHeight*.54),25])
let selectionSequence=0
let mapRequest: AbortController | undefined
let refreshTimer: ReturnType<typeof setTimeout> | undefined
function stopRefresh() {
  clearTimeout(refreshTimer)
  mapRequest?.abort()
  mapRequest = undefined
  loading.value = false
}
async function load() {
  stopRefresh()
  const request = new AbortController()
  mapRequest = request
  const options = { signal: request.signal }
  loading.value = true
  error.value = ''
  try {
    const [state, catalog] = await Promise.all([
      $fetch<MapState>('/api/map', options),
      $fetch<CommunityRecord<PurposeData>[]>('/api/records/purpose-type', { ...options, query: { all: true } }),
      loadBootstrap()
    ])
    if (request !== mapRequest) return
    for (const layer of state.layers) layer.enabled = localLayerVisibility.value[layer.id] ?? layer.enabled
    purposes.value = catalog
    mapState.value = state
    mapLoaded.value = true
    const current = selected.value
    if (current && !pending.value && !editingTarget.value) {
      const fresh = state.features.find(x => x.kind === current.kind && x.id === current.id)
      if (fresh) selected.value = fresh
      else if (!usePanel.value?.dirty && !usePanel.value?.busy) clearPlaceSelection()
    }
  } catch (e) {
    if (request === mapRequest) error.value = errorMessage(e)
  } finally {
    if (request === mapRequest) {
      mapRequest = undefined
      loading.value = false
    }
  }
}
async function choose(item: MapFeature, focus = true, confirmed = false, updateRoute = true) {
  if (!confirmed && !mayLeaveUse()) return false
  closeSpatial()
  const request = ++selectionSequence
  if (updateRoute) void router.replace({ query: { ...route.query, place: item.kind === 'point' ? item.id : undefined } })
  searchResults.value = filterOpen.value = layerOpen.value = false
  selected.value = item
  detail.value = null
  uses.value = []
  useOpen.value = false
  inspectionId.value = ''
  mobilePane.value = 'place'
  error.value = ''
  if (focus) canvas.value?.focus(item.shape)
  if (item.kind !== 'point') return true
  try {
    const [place, records] = await Promise.all([
      $fetch<PointDetailDto>(`/api/points/${item.id}`),
      $fetch<CommunityRecord<UseData>[]>('/api/records/use', { query: { parentId: item.id, all: true } })
    ])
    if (request !== selectionSequence) return false
    detail.value = place
    uses.value = records
    const active = records.filter(x => !x.archived && x.data.state !== '已结束')
    if (active.length === 1) {
      useId.value = active[0]!.id
      useOpen.value = true
    }
    return true
  } catch (e) {
    if (request === selectionSequence) error.value = errorMessage(e)
    return false
  }
}
function clearPlaceSelection(){++selectionSequence;selected.value=null;detail.value=null;uses.value=[];useOpen.value=false;inspectionId.value=''}
function closePlace(){if(!mayLeaveUse())return;void router.replace({query:{...route.query,place:undefined}});clearPlaceSelection()}
function openUse(record:CommunityRecord<UseData>|null){if(!mayLeaveUse())return;useId.value=record?.id??'';useOpen.value=true;mobilePane.value='use'}
async function refreshSelection() {
  const feature = selected.value, request = selectionSequence
  if (!feature) return false
  await load()
  if (request !== selectionSequence) return false
  const fresh = mapState.value.features.find(x => x.id === feature.id && x.kind === feature.kind)
  if (!fresh) return false
  return choose(fresh, false, true, false)
}
async function useSaved(record: CommunityRecord<UseData>) {
  if (!await refreshSelection()) return
  useId.value = record.id
  useOpen.value = true
  mobilePane.value = 'use'
}
async function refreshed() {
  const check = inspectionId.value
  if (!await refreshSelection()) return
  inspectionId.value = check
  mobilePane.value = 'inspection'
}
async function saveShape(kind: string, id: string, revision: number) {
  if (!pending.value || sketching.value || saving.value) return
  saving.value = true
  error.value = ''
  stopRefresh()
  try {
    const feature = await $fetch<MapFeature>(`/api/map/shapes/${kind}/${id}`, {
      method: 'PUT', body: { shape: pending.value, revision }, retry: 0
    })
    cancelGeometry()
    const items = mapState.value.features
    const index = items.findIndex(x => x.kind === kind && x.id === id)
    if (index < 0) items.push(feature)
    else items[index] = feature
    await choose(feature, false)
  } catch (e) { error.value = errorMessage(e) }
  finally { saving.value = false }
}
function newPlace(){editingPoint.value=null;editor.value=true}
async function created(point: PointDto) {
  const request = selectionSequence
  cancelGeometry()
  await load()
  if (selectionSequence !== request) return
  const feature = mapState.value.features.find(x => x.kind === 'point' && x.id === point.id)
  if (feature) await choose(feature)
}
function editShape(){if(selected.value&&mayLeaveUse()){editingTarget.value=selected.value;canvas.value?.edit(selected.value.shape);useOpen.value=false;inspectionId.value=''}}
function gridChanged(){closePlace();const feature=mapState.value.features.find(x=>x.kind==='grid'&&x.id===filter.grid);if(feature&&!pending.value)canvas.value?.focus(feature.shape)}
async function gridCreated(grid: { id: string }) {
  const request = selectionSequence
  cancelGeometry()
  await load()
  if (selectionSequence !== request) return
  filter.grid = grid.id
  showGridBoundaries.value = true
  gridChanged()
}
async function editFeature(item: MapFeature) {
  if (!await choose(item, false)) return
  if (pending.value || sketching.value || selected.value?.id !== item.id) return
  editingTarget.value = item
  if (item.kind === 'grid') {
    filter.grid = item.id
    showGridBoundaries.value = true
  }
  canvas.value?.edit(item.shape)
}
function reloadMapLayers(layers: MapState['layers']) {
  mapState.value.layers = layers.map(layer => ({ ...layer, enabled: localLayerVisibility.value[layer.id] ?? layer.enabled }))
}
function scheduleRefresh() {
  clearTimeout(refreshTimer)
  refreshTimer = setTimeout(() => {
    if (!listMode.value && !loading.value && !pending.value && !sketching.value && !saving.value && !editingTarget.value) void load()
  }, 180)
}
function openFilters() {
  filterOpen.value = !filterOpen.value
  if (filterOpen.value) {
    layerOpen.value = false
    searchResults.value = false
    scheduleRefresh()
  }
}
function openLayers() {
  layerOpen.value = !layerOpen.value
  if (layerOpen.value) {
    filterOpen.value = false
    searchResults.value = false
  }
}
function selectPurpose(id: string) { filter.purpose = id; scheduleRefresh() }
function onMapReturn() { if (document.visibilityState === 'visible') scheduleRefresh() }
// Keep URL navigation and user selection separate. The route watcher also handles
// same-path list links, browser Back/Forward, and direct links during map loading.
watch([()=>route.query.place, listMode, mapLoaded, mapReady,()=>mapState.value.features],()=>{
  if(listMode.value)return
  const placeId=typeof route.query.place==='string'?route.query.place:''
  if(!placeId){if(selected.value?.kind==='point')clearPlaceSelection();return}
  if(!mapLoaded.value||!mapReady.value)return
  if(selected.value?.kind==='point'&&selected.value.id===placeId)return
  const item=mapState.value.features.find(x=>x.kind==='point'&&x.id===placeId)
  if(item)void choose(item,true,true,false)
  else if(selected.value)clearPlaceSelection()
},{immediate:true})
watch(listMode, mode => {
  if (mode) {
    closeSpatial()
    stopRefresh()
    mapReady.value = false
    mapLoaded.value = false
    clearPlaceSelection()
  } else void load()
})
onMounted(() => {
  if (!listMode.value) void load()
  document.addEventListener('visibilitychange', onMapReturn)
  window.addEventListener('focus', onMapReturn)
})
onBeforeUnmount(() => {
  ++selectionSequence
  stopRefresh()
  document.removeEventListener('visibilitychange', onMapReturn)
  window.removeEventListener('focus', onMapReturn)
})
useHead({title:'社区地图'})
</script>
<template>
  <PointsList v-if="listMode" embedded @view-map="switchMode('map')" />
  <div v-else class="community-map" :class="{'panes-open':selected&&!pending,'spatial-open':spatialOpen}" data-testid="map-workspace">
    <OfflineMap ref="canvas" v-model="pending" :topic="topic" :features="filtered" :layers="mapState.layers" :selected-id="selected?.id" :focus-padding="focusPadding" immersive :load-depth="loadDepth" :export-features="exportFeatures" height="100%" @choose="choose" @edit="editFeature" @begin="beginDrawing" @sketching="sketching=$event" :editable="!spatialOpen && !saving && !usePanel?.dirty && !usePanel?.busy"
      :highlighted-ids="spatialPanel?.highlightedIds" @tool-result="showSpatialResult" @tool-cancel="clearSpatial" @ready="mapReady=true" @reload-layers="reloadMapLayers" />
    <div class="map-search floating">
      <div class="flex gap-2">
        <UInput v-model="query" @update:model-value="searchChanged" @focus="searchChanged" @keydown.esc="searchResults=false"
          placeholder="场所、地址、联系人、用途" aria-label="搜索场所、店名、地址、联系人或用途" icon="i-lucide-search" class="min-w-0 flex-1">
          <template v-if="query" #trailing>
            <UButton icon="i-lucide-x" aria-label="清空搜索" size="xs" color="neutral" variant="ghost" @click="query='';searchResults=false" />
          </template>
        </UInput>
        <UButton icon="i-lucide-list-filter" aria-label="筛选地图" color="neutral" :variant="filterOpen?'solid':'outline'" @click="openFilters" />
        <UButton icon="i-lucide-layers" aria-label="图层显示" color="neutral" :variant="layerOpen?'solid':'outline'" @click="openLayers" />
        <UButton icon="i-lucide-list" aria-label="列表模式" color="neutral" variant="outline" @click="switchMode('list')" />
      </div>
      <div v-if="filterOpen" class="space-y-3 mt-3">
        <div class="flex gap-1 flex-wrap">
          <UButton v-for="item in types" :key="item.value" :label="item.label" size="sm" :variant="filter.type===item.value?'solid':'ghost'" @click="filter.type=item.value" />
        </div>
        <div class="flex gap-1 flex-wrap">
          <UButton v-for="item in purposeOptions" :key="item.value" :label="item.label" size="sm" :variant="filter.purpose===item.value?'solid':'ghost'" @click="selectPurpose(item.value)" />
        </div>
        <UButton label="仅有未完成问题" size="sm" :variant="filter.issues?'solid':'outline'" @click="filter.issues=!filter.issues" />
        <div class="flex justify-between text-sm text-muted"><span>{{ matches.length }} 个场所</span><button @click="clearFilters">清空筛选</button></div>
      </div>
      <div v-if="layerOpen" class="space-y-2 mt-3">
        <p class="text-xs text-muted">本机临时显示设置，图层默认值在系统设置中修改。</p>
        <UFormField label="地图专题">
          <USelect v-model="topic" :items="mapTopics" class="w-full" />
        </UFormField>
        <div v-if="legend.length" class="flex flex-wrap gap-2 text-xs">
          <span v-for="entry in legend" :key="entry.label" class="inline-flex items-center gap-1">
            <span class="size-2.5 rounded-full" :style="{ backgroundColor: entry.color }" />{{ entry.label }}
          </span>
        </div>
        <USwitch v-model="showGridBoundaries" label="网格边界" size="sm" />
        <USwitch v-for="layer in mapState.layers" :key="layer.id" :model-value="layer.enabled" :label="layer.name" size="sm" @update:model-value="value=>toggleLayer(layer,!!value)" />
        <UFormField label="影像渲染深度"><USelect v-model="loadDepth" :items="[{label:'0 · 原始层级',value:0},{label:'1 · 高清 +1 级',value:1},{label:'2 · 高清 +2 级',value:2},{label:'3 · 高清 +3 级',value:3}]" class="w-full" /></UFormField>
        <UButton label="导出地图" icon="i-lucide-download" variant="outline" @click="openExport" />
      </div>
      <div v-if="searchTerm && searchResults" class="map-search-results">
        <button v-for="item in matches.slice(0,20)" :key="item.id" @click="choose(item)">
          {{ item.name }}<small class="block text-muted">{{ [item.address,item.contact].filter(Boolean).join(' · ') }}</small>
        </button>
        <p v-if="matches.length>20" class="p-2 text-sm text-muted">显示前 20 个，共 {{ matches.length }} 个场所</p>
        <p v-if="!matches.length" class="p-2 text-muted">{{ loading?'搜索中…':'没有匹配场所' }}</p>
      </div>
    </div>
    <button v-if="!spatialOpen&&topic!=='base'&&!selected&&!pending&&!layerOpen" class="topic-badge floating text-xs"
      aria-label="查看专题图例" title="查看专题图例" @click="openLayers">{{ topicLabel }} · 图例</button>
    <div class="grid-toolbar floating">
      <GridTreeSelect v-model="filter.grid" allow-all placeholder="选择地图网格" @update:model-value="gridChanged" />
      <UButton label="空间工具" icon="i-lucide-scan" title="框选、圈选、测量和网格统计" :variant="spatialOpen?'solid':'outline'"
        :disabled="!mapReady||!!pending||sketching||!!editingTarget" @click="toggleSpatial" />
    </div>
    <MapSpatialPanel v-if="spatialOpen" ref="spatialPanel" v-model:boundaries="showGridBoundaries" class="spatial-panel floating"
      :places="matches" :grids="gridFeatures" :grid-id="filter.grid" :active="spatialTool" :result="spatialResult"
      @start="startSpatial" @undo="canvas?.undoTool()" @finish="finishSpatial" @reset="resetSpatial"
      @close="closeSpatial" @refresh="load" @locate="item=>canvas?.focus(item.shape)" />
    <UAlert v-if="error" :description="error" color="error" class="map-error" closable @update:open="value=>{if(!value)error=''}" />
    <div v-if="pending" class="map-save floating">
      <strong>{{ editingTarget ? `修改${editingTarget.kind==='grid'?'网格边界':'场所位置'} · ${editingTarget.name}` : pending.type==='Point'?'已标记位置':`已画 ${pending.type==='MultiPolygon'?pending.areas?.length:1} 个区域` }}</strong>
      <div class="flex gap-2 flex-wrap mt-2">
        <UButton v-if="editingTarget" :label="editingTarget.kind==='grid'?'保存网格边界':'保存场所位置'" :loading="saving" :disabled="sketching" @click="saveShape(editingTarget.kind,editingTarget.id,editingTarget.revision)" />
        <template v-else>
          <UButton label="新建场所" icon="i-lucide-plus" :disabled="saving||sketching" @click="newPlace" />
          <template v-if="pending.type!=='Point'">
            <UButton label="新建网格" variant="outline" :disabled="saving||sketching" @click="editingGrid=null;gridEditor=true" />
            <UButton label="更新网格边界" color="neutral" variant="outline" :loading="saving" :disabled="!boundaryTarget||sketching" :title="boundaryTarget?'':'请在上方选择要更新的网格'" @click="saveShape('grid',boundaryTarget,mapState.features.find(x=>x.kind==='grid'&&x.id===boundaryTarget)?.revision??0)" />
          </template>
        </template>
        <UButton label="取消" color="neutral" variant="ghost" :disabled="saving" @click="cancelGeometry" />
      </div>
    </div>
    <div v-if="selected && !pending" class="map-pane-stack" :class="{'has-use':useOpen,'has-inspection':!!inspectionId}">
      <div class="map-mobile-tabs floating"><button :class="{active:mobilePane==='place'}" @click="mobilePane='place'">场所信息</button><button v-if="useOpen" :class="{active:mobilePane==='use'}" @click="mobilePane='use'">使用情况</button><button v-if="inspectionId" :class="{active:mobilePane==='inspection'}" @click="mobilePane='inspection'">排查详情</button><UButton icon="i-lucide-x" aria-label="关闭全部详情" color="neutral" variant="ghost" @click="closePlace" /></div>
      <aside class="map-pane floating" :class="{'mobile-active':mobilePane==='place'}" aria-label="场所信息窗"><header><div><small>{{ selected.kind==='grid'?'网格范围':'场所信息' }}</small><h2>{{ selected.name }}</h2></div><UButton icon="i-lucide-x" aria-label="关闭场所信息" color="neutral" variant="ghost" @click="closePlace" /></header><div class="pane-scroll"><template v-if="detail"><div v-if="detail.photos?.length" class="place-cover"><img :src="`/photos/${detail.photos[0]!.id}?size=thumb`" alt="场所照片" /></div><p>{{ detail.point.address }}</p><p class="text-sm text-muted mt-2">{{ detail.point.communityName }} · {{ detail.point.typeName }}</p><p v-if="detail.point.contact||detail.point.phone" class="text-sm mt-2">{{ detail.point.contact }} {{ detail.point.phone }}</p><div class="flex gap-2 flex-wrap mt-3"><UButton label="修改场所" size="sm" variant="outline" @click="editingPoint=detail.point;editor=true" /><UButton label="修改位置" size="sm" color="neutral" variant="outline" @click="editShape" /><UButton :to="{path:'/inspections/new',query:{pointId:selected.id,returnTo}}" label="登记排查" size="sm" /></div><section class="pane-section"><div class="flex items-center justify-between"><h3>使用情况 <small>{{ shownUses.length }}</small></h3><UButton label="添加" icon="i-lucide-plus" size="sm" variant="ghost" @click="openUse(null)" /></div><UCheckbox v-if="uses.some(x=>x.archived||x.data.state==='已结束')" v-model="showEnded" label="包括已结束" class="my-2" /><button v-for="item in shownUses" :key="item.id" class="pane-record" :class="{active:useOpen&&useId===item.id}" @click="openUse(item)"><span class="text-2xl">{{ purpose(item.data.purposeId)?.data.icon }}</span><span class="flex-1"><strong>{{ item.name }}</strong><small>{{ item.data.position }} · {{ purpose(item.data.purposeId)?.name }} · {{ item.data.state }}</small></span><UIcon name="i-lucide-chevron-right" /></button><p v-if="!shownUses.length" class="text-sm text-muted py-3">尚未登记使用情况</p></section><section class="pane-section"><h3>排查概览 <small v-if="detail.inspections.length">{{ detail.inspections.length }} 次<span v-if="detail.openIssues.length"> · {{ detail.openIssues.length }} 项待完成</span></small></h3><button v-for="check in detail.inspections" :key="check.id" class="pane-record" :class="{active:inspectionId===check.id}" @click="inspectionId=check.id;mobilePane='inspection'"><span class="flex-1"><strong>{{ check.inspectionTypeName||'日常检查' }}</strong><small>{{ check.date }} · {{ check.useName||'整个场所' }} · {{ check.inspector }}</small></span><UBadge :color="check.result==='normal'?'success':check.result==='incomplete'?'neutral':check.openIssueCount?'warning':'success'" variant="subtle">{{ check.result==='normal'?'正常':check.result==='incomplete'?'未完成':check.openIssueCount?`${check.openIssueCount} 项待办`:'已完成' }}</UBadge></button><p v-if="!detail.inspections.length" class="text-sm text-muted py-3">暂无排查记录</p></section></template><template v-else-if="selected.kind==='grid'"><div class="flex gap-2 flex-wrap"><UButton label="网格统计与超界检查" @click="inspectGrid(selected.id)" /><UButton label="修改网格边界" variant="outline" @click="editShape" /><UButton label="网格设置" variant="outline" @click="editingGrid=bootstrap?.communities.find(x=>x.id===selected?.id)??null;gridEditor=true" /></div></template><p v-else class="text-muted">正在读取场所…</p></div></aside>
      <aside v-if="useOpen&&detail" class="map-pane floating" :class="{'mobile-active':mobilePane==='use'}" aria-label="使用情况窗"><header><div><small>{{ detail.point.name }}</small><h2>{{ currentUse?'使用情况':'添加使用情况' }}</h2></div><UButton icon="i-lucide-x" aria-label="关闭使用情况" color="neutral" variant="ghost" @click="closeUse" /></header><div class="pane-scroll"><UseDetailPanel :return-to="returnTo" ref="usePanel" :key="useId||'new'" :point-id="detail.point.id" :record="currentUse" @saved="useSaved" @cancel="useOpen=false;mobilePane='place'" /></div></aside>
      <aside v-if="inspectionId" class="map-pane floating" :class="{'mobile-active':mobilePane==='inspection'}" aria-label="排查详情窗"><header><h2>排查详情</h2><UButton icon="i-lucide-x" aria-label="关闭排查详情" color="neutral" variant="ghost" @click="inspectionId='';mobilePane='place'" /></header><div class="pane-scroll"><MapInspectionPanel :return-to="returnTo" :id="inspectionId" @changed="refreshed" /></div></aside>
    </div>

    <GridEditor v-model:open="gridEditor" :record="editingGrid" :shape="pending" :initial-parent-id="filter.grid==='all'?'':filter.grid" @saved="gridCreated" />
    <PointEditor v-model:open="editor" :point="editingPoint" :initial-coordinates="pendingCoordinates" :initial-shape="pending" @saved="created" />
    <UModal v-model:open="exportOpen" title="导出地图" :dismissible="!exporting" :close="!exporting">
      <template #body><div class="space-y-3">
        <UFormField label="地图标题"><UInput v-model="exportTitle" maxlength="48" placeholder="留空使用默认标题" class="w-full" :disabled="exporting" /></UFormField>
        <div class="field-grid"><UFormField label="倍率"><UInput v-model.number="exportScale" type="number" min="1" max="8" step="1" class="w-full" :disabled="exporting" /></UFormField><UFormField label="分区"><UInput v-model.number="exportPartitions" type="number" min="1" max="8" step="1" class="w-full" :disabled="exporting" /></UFormField></div>
        <p>分辨率：{{ exportResolution[0] }} × {{ exportResolution[1] }}；预计主画布内存约 {{ Math.ceil(exportResolution[0]*exportResolution[1]*4/1048576) }} MiB</p><p v-if="exporting" role="status">已完成 {{ exportProgress }} / {{ exportTotal }} 个分区</p>
        <div class="space-y-2"><UCheckbox v-for="layer in mapState.layers" :key="layer.id" :model-value="exportLayerIds.includes(layer.id)" :label="layer.name" :disabled="exporting" @update:model-value="value=>toggleExportLayer(layer.id,!!value)" /></div>
        <div class="space-y-2"><UCheckbox v-model="exportAll" label="全部场所（忽略当前筛选）" :disabled="exporting" /><p data-testid="map-export-count" class="text-sm text-muted">匹配 {{ exportPointCount }} 个场所{{ exportAll?'（全部）':'（当前筛选）' }}，仅导出当前视野中的标记。</p></div><div class="flex flex-wrap gap-4"><UCheckbox v-model="exportMarkers" label="场所标记" :disabled="exporting" /><UCheckbox v-model="exportGrids" label="网格区域" :disabled="exporting" /></div>
        <UAlert v-if="exportError" :description="exportError" color="error" />
      </div></template>
      <template #footer><UButton :label="exporting?'取消导出':'取消'" color="neutral" variant="outline" @click="cancelExport" /><UButton label="导出 PNG" :loading="exporting" :disabled="exporting" @click="exportMap" /></template>
    </UModal>
  </div>
</template>
<style scoped>
.spatial-panel{position:absolute;top:78px;left:14px;width:340px;max-height:calc(100% - 110px);padding:12px;overflow:auto;overscroll-behavior:contain;z-index:7}
@media(max-width:900px){.spatial-panel{top:auto;bottom:28px;left:12px;width:min(340px,calc(100% - 24px));max-height:44%}.spatial-open .grid-toolbar{top:74px}}
.topic-badge{position:absolute;left:14px;bottom:50px;z-index:3;padding:7px 12px;cursor:pointer}
.community-map{container-type:inline-size;position:relative;width:100%;height:100%;isolation:isolate;background:#e6e9e5}.floating{background:white;border:1px solid #dfe5e0;border-radius:12px;box-shadow:0 4px 20px #17211e24}.map-search{max-height:calc(100% - 44px);overflow:auto;overscroll-behavior:contain;position:absolute;left:14px;top:14px;width:340px;padding:10px;z-index:12}.map-search-results{max-height:270px;overflow:auto;margin-top:8px}.map-search-results button{display:block;width:100%;padding:9px;text-align:left;border-top:1px solid var(--border)}.map-error{position:absolute;left:370px;right:20px;top:80px;z-index:20}.map-save{position:absolute;bottom:45px;left:50%;transform:translateX(-50%);max-width:calc(100% - 140px);padding:14px;z-index:9}.map-pane-stack{position:absolute;top:78px;left:14px;bottom:34px;z-index:7;display:flex;gap:10px;max-width:calc(100% - 85px);pointer-events:none;align-items:flex-start}.map-pane{width:340px;max-height:100%;display:flex;flex-direction:column;pointer-events:auto;overflow:hidden;flex-shrink:0}.map-pane header{display:flex;align-items:center;justify-content:space-between;gap:8px;padding:14px;border-bottom:1px solid var(--border);flex:none}.map-pane h2{font-size:17px;font-weight:600;line-height:25px}.map-pane header small{font-size:12px;color:var(--text-3)}.pane-scroll{padding:14px;overflow:auto;overscroll-behavior:contain;min-height:0}.place-cover{margin:-14px -14px 12px}.place-cover img{width:100%;max-height:180px;object-fit:cover}.pane-section{border-top:1px solid var(--border);padding-top:14px;margin-top:16px}.pane-section h3{font-weight:600}.pane-section h3 small{color:var(--text-3);font-weight:400}.pane-record{display:flex;align-items:center;gap:10px;width:100%;padding:12px 6px;text-align:left;border-bottom:1px solid var(--border);border-radius:4px}.pane-record strong{display:block;font-weight:500}.pane-record small{display:block;font-size:12px;color:var(--text-3);line-height:20px}.pane-record.active{background:var(--brand-50)}.map-hint{position:absolute;bottom:38px;left:14px;padding:9px 13px;color:var(--text-3);font-size:12px;z-index:3}.grid-toolbar{position:absolute;top:14px;left:50%;transform:translateX(-50%);z-index:11;display:flex;gap:10px;align-items:center;padding:8px 10px;max-width:360px}.grid-toolbar>:first-child{width:190px;min-width:0;flex:1 1 190px;overflow:hidden}.grid-toolbar :deep(button[role='switch']){width:32px!important;height:18px!important;min-width:32px!important;min-height:18px!important}.grid-toolbar>:last-child{white-space:nowrap;flex:none}.map-mobile-tabs{display:none}.map-pane :deep(.detail-grid){grid-template-columns:repeat(2,minmax(0,1fr))}
@media(min-width:901px) and (max-width:1250px){.map-pane{width:290px}.map-pane-stack{gap:6px}.map-pane-stack.has-use.has-inspection .map-pane{width:calc((100cqw - 110px)/3)}}
@media(max-width:1150px){.grid-toolbar{top:76px;left:auto;right:14px;transform:none}}
@media(max-width:900px){.community-map.panes-open :deep(.layer-dock){display:none}.grid-toolbar{top:126px;left:12px;right:auto;max-width:calc(100% - 24px);z-index:10}.map-search{left:12px;right:12px;width:auto;top:12px}.map-pane-stack{left:12px;right:12px;top:auto;bottom:30px;max-width:none;height:54%;display:flex;flex-direction:column;gap:5px;align-items:stretch}.map-mobile-tabs{display:flex;align-items:center;gap:3px;pointer-events:auto;padding:3px 5px;flex:none}.map-mobile-tabs button{padding:8px 9px;font-size:13px}.map-mobile-tabs button.active{color:var(--brand-700);background:var(--brand-50);border-radius:8px}.map-mobile-tabs :last-child{margin-left:auto}.map-pane{display:none;width:100%;max-height:none;flex:1;min-height:0}.map-pane.mobile-active{display:flex}.map-pane header{padding:9px 12px}.map-pane header h2{font-size:15px}.pane-scroll{padding:12px}.map-save{left:12px;right:12px;transform:none;max-width:none;bottom:34px}.map-error{left:12px;right:12px;top:125px}.map-hint{left:12px;right:100px;bottom:36px;line-height:18px}.map-pane-stack.has-inspection~:deep(.layer-switch){bottom:34px}}
</style>
