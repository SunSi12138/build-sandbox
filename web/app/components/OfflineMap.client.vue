<script setup lang="ts">
import OLMap from 'ol/Map'
import View from 'ol/View'
import { buffer, getCenter, getHeight, getWidth } from 'ol/extent'
import { unByKey } from 'ol/Observable'
import type { EventsKey } from 'ol/events'
import Feature from 'ol/Feature'
import Point from 'ol/geom/Point'
import LineString from 'ol/geom/LineString'
import { createBox } from 'ol/interaction/Draw'
import Polygon from 'ol/geom/Polygon'
import MultiPolygon from 'ol/geom/MultiPolygon'
import Geometry from 'ol/geom/Geometry'
import TileLayer from 'ol/layer/Tile'
import VectorTileLayer from 'ol/layer/VectorTile'
import VectorLayer from 'ol/layer/Vector'
import VectorSource from 'ol/source/Vector'
import XYZ from 'ol/source/XYZ'
import VectorTileSource from 'ol/source/VectorTile'
import MVT from 'ol/format/MVT'
import type ImageTile from 'ol/ImageTile'
import type VectorTile from 'ol/VectorTile'
import type RenderFeature from 'ol/render/Feature'
import type { MapLibreLayer } from '@geoblocks/ol-maplibre-layer'
import TileState from 'ol/TileState'
import { createMvtStyle } from '~/utils/mvtStyle'
import { Draw, Modify, Snap, DragRotate, defaults as defaultInteractions } from 'ol/interaction'
import { fromLonLat, getPointResolution, toLonLat } from 'ol/proj'
import { Fill, Stroke, Style, Circle, Text } from 'ol/style'
import { configureDeepRaster, rasterPreload, readMapView, type SavedMapView } from '~/utils/mapRendering'
import 'ol/ol.css'
import { drawMapDetails } from '~/utils/mapExport'
import { mapLegend, mapSymbol, mapTopics, type MapTopic } from '~/utils/mapTopics'
import type { GeoShape, MapFeature, MapLayer } from '~/types/community'

const props = withDefaults(defineProps<{ topic?: MapTopic; highlightedIds?: string[]; features?: MapFeature[]; layers?: MapLayer[]; editable?: boolean; selectedId?: string; height?: string; immersive?: boolean; focusPadding?: number[]; loadDepth?: number; exportFeatures?: MapFeature[] }>(), { topic: 'base', highlightedIds: () => [], features: () => [], layers: () => [], editable: true, height: '65vh' })
const highlighted = computed(() => new Set(props.highlightedIds))
const shape = defineModel<GeoShape | null>({ default: null })
type MapTool = 'box' | 'polygon' | 'line' | 'area'
const emit = defineEmits<{
  toolResult: [result: { kind: MapTool; coordinates: number[][] }]
  toolCancel: []
  choose: [feature: MapFeature]; coordinate: [coordinate: number[]]; edit: [feature: MapFeature]; begin: []; ready: []; sketching: [active: boolean]; reloadLayers: [layers: MapLayer[]] }>()
const element = useTemplateRef<HTMLElement>('mapElement')
const mode = ref<'view' | 'Point' | 'Polygon' | 'edit'>('view')
const snapEnabled = ref(true), sketching = ref(false), vertices = ref(0)
const rotation = ref(0)
const isRotated = computed(() => Math.abs(Math.sin(rotation.value / 2)) > 0.01)
function resetNorth() { map?.getView().animate({ rotation: 0, duration: 250 }) }
const mapViewKey = 'community-gis.map-view.v1'
function initialMapView(): SavedMapView {
  if (props.immersive) {
    try {
      const saved = readMapView(localStorage.getItem(mapViewKey))
      if (saved) return saved
    } catch { /* Local storage is optional. */ }
  }
  return { longitude: 88.893426, latitude: 29.274331, zoom: 16 }
}
function rememberMapView() {
  if (!props.immersive || !map) return
  const view = map.getView(), center = view.getCenter(), zoom = view.getZoom()
  if (!center || zoom === undefined) return
  const [longitude, latitude] = toLonLat(center)
  try {
    const value = JSON.stringify({ longitude, latitude, zoom })
    if (readMapView(value)) localStorage.setItem(mapViewKey, value)
  } catch { /* Local storage is optional. */ }
}
watch(sketching, value => emit('sketching', value), { flush: 'sync' })
let map: OLMap | undefined, draw: Draw | undefined, modify: Modify | undefined, snaps: Snap[] = []
// Keep original geometries in a spatial index for snapping and selection.
// Only a buffered viewport is copied into the display layer.
const source = new VectorSource<Feature<Geometry>>()
const display = new VectorSource<Feature<Geometry>>()
const editing = new VectorSource<Feature<Geometry>>()
const toolSource = new VectorSource<Feature<Geometry>>()
let toolKind: MapTool | undefined
let toolVertices = 0
type NativeTileLayer = TileLayer<XYZ> | VectorTileLayer
type BaseTileLayer = NativeTileLayer | MapLibreLayer
type LayerEntry = { layer: BaseTileLayer; signature: string; item: MapLayer; styleAbort?: AbortController; candidate?: MapLibreLayer; styleState?: 'loading' | 'ready' | 'failed'; styleTimer?: ReturnType<typeof setTimeout> }
const tiles = new Map<string, LayerEntry>()
const tileControllers = new WeakMap<BaseTileLayer, AbortController>()
const layerProblems = ref<Record<string, string>>({})
const layerErrors = computed(() => Object.values(layerProblems.value))
function clearLayerProblem(id: string) {
  if (!layerProblems.value[id]) return
  const next = { ...layerProblems.value }; delete next[id]; layerProblems.value = next
}
function setLayerProblem(item: MapLayer, message: string) {
  layerProblems.value = { ...layerProblems.value, [item.id]: item.name + '：' + message }
}
function disposeTile(layer: BaseTileLayer) {
  tileControllers.get(layer)?.abort()
  layer.dispose()
}
function removeBaseLayer(layer: BaseTileLayer, owner = map) {
  try { owner?.removeLayer(layer) } finally { disposeTile(layer) }
}
function cancelStyled(entry: LayerEntry) {
  entry.styleAbort?.abort()
  clearTimeout(entry.styleTimer)
  entry.styleAbort = undefined; entry.styleTimer = undefined
  if (entry.candidate) {
    const candidate = entry.candidate; entry.candidate = undefined
    removeBaseLayer(candidate)
  }
  if (entry.styleState === 'loading') entry.styleState = undefined
}
function disposeEntry(entry: LayerEntry) {
  cancelStyled(entry)
  removeBaseLayer(entry.layer)
}
const layerZIndex = (item: MapLayer) => item.annotation ? 1000 + item.sortOrder : Math.min(90, item.sortOrder)
function applyLayerSettings(layer: BaseTileLayer, item: MapLayer) {
  layer.setVisible(item.enabled); layer.setOpacity(item.opacity); layer.setZIndex(layerZIndex(item))
}
async function upgradeStyle(entry: LayerEntry) {
  if (!entry.item.styleUrl || !entry.item.enabled || entry.styleState || !map) return
  const id = entry.item.id, owner = map
  const request = new AbortController()
  entry.styleAbort = request; entry.styleState = 'loading'
  const active = () => !request.signal.aborted && tiles.get(id) === entry && map === owner
  const fallback = () => {
    if (!active()) return
    entry.styleState = 'failed'
    cancelStyled(entry)
  }
  try {
    const { externalVectorStyle } = await import('~/utils/mapStyle.client')
    const { layer } = await externalVectorStyle(entry.item.styleUrl, request.signal)
    if (!active()) { disposeTile(layer); return }
    entry.candidate = layer
    applyLayerSettings(layer, entry.item)
    owner.addLayer(layer)
    const gl = layer.mapLibreMap
    if (!gl) { fallback(); return }
    gl.once('load', () => {
      if (!active() || entry.candidate !== layer) return
      clearTimeout(entry.styleTimer); entry.styleTimer = undefined
      const basic = entry.layer
      entry.layer = layer; entry.candidate = undefined; entry.styleState = 'ready'
      entry.styleAbort = undefined
      removeBaseLayer(basic, owner)
      owner.render()
    })
    gl.on('error', event => {
      // Sparse tile coverage is normal; missing style assets or a failed
      // renderer fall back to the native vector layer, not an empty map.
      const error = event.error as Error & { status?: number; url?: string }
      if (error.status === 404 && error.url?.includes('/api/map/tiles/')) return
      if (entry.styleState === 'loading') queueMicrotask(fallback)
    })
    entry.styleTimer = setTimeout(fallback, 15000)
    owner.render()
  } catch {
    fallback()
  }
}
async function requestTile(url: string, signal: AbortSignal) {
  // Retry transient connection/server errors, not genuine missing coverage.
  for (let attempt = 0; ; attempt++) {
    if (signal.aborted) throw new DOMException('Aborted', 'AbortError')
    try {
      const response = await fetch(url, { signal, cache: 'no-cache' })
      if (response.status < 500 || attempt >= 2) return response
    } catch (error) {
      if (signal.aborted || attempt >= 2) throw error
    }
    await new Promise<void>(resolve => setTimeout(resolve, 150 * (attempt + 1)))
  }
}
let resizing: ResizeObserver | undefined
function geometry(value: GeoShape) { return value.type === 'Point' ? new Point(fromLonLat(value.coordinates[0]!)) : value.type === 'MultiPolygon' ? new MultiPolygon((value.areas ?? []).map(area => [area.map(x => fromLonLat(x))])) : new Polygon([value.coordinates.map(x => fromLonLat(x))]) }
function readShape(g: Geometry): GeoShape {
  const xy = (coordinate: number[]) => toLonLat(coordinate).map(x => Number(x.toFixed(8)))
  if (g instanceof Point) return { type: 'Point', coordinates: [xy(g.getCoordinates())] }
  if (g instanceof MultiPolygon) { const areas = g.getCoordinates().map(p => p[0]!.map(xy)); return { type: 'MultiPolygon', coordinates: areas[0]!, areas } }
  return { type: 'Polygon', coordinates: (g as Polygon).getCoordinates()[0]!.map(xy) }
}
function featureStyle(feature: { get: (key: string) => unknown }, resolution: number, printTopic?: MapTopic) {
  const count = feature.get('clusterSize') as number | undefined
  if (count) {
    const color = feature.get('clusterColor') as string
    return [new Style({
      zIndex: 12,
      image: new Circle({
        radius: Math.min(26, 13 + Math.log2(count)),
        fill: new Fill({ color }), stroke: new Stroke({ color: '#fff', width: 2 }),
      }),
      text: new Text({
        text: String(count), font: '600 13px sans-serif', fill: new Fill({ color: '#fff' }),
        stroke: new Stroke({ color: '#17211e80', width: 2 }),
      }),
    })]
  }
  const item = feature.get('record') as MapFeature | undefined
  if (!item) return []
  const { color } = mapSymbol(printTopic ?? props.topic, item)
  const grid = item.kind === 'grid'
  const selected = printTopic === undefined && (props.selectedId === item.id || (!grid && highlighted.value.has(item.id)))
  const base = new Style({
    zIndex: grid ? 0 : 10,
    fill: new Fill({ color: color + (grid ? '15' : '30') }),
    stroke: new Stroke({ color, width: selected ? 4 : 2, lineDash: grid ? [6, 5] : undefined }),
    image: new Circle({ radius: selected ? 7 : 5, fill: new Fill({ color }), stroke: new Stroke({ color: '#fff', width: 2 }) }),
  })
  const styles = [base]
  if (selected) styles.unshift(new Style({
    zIndex: grid ? -1 : 9,
    stroke: new Stroke({ color: '#155eef', width: 8 }),
    image: new Circle({ radius: 11, fill: new Fill({ color: '#155eef' }) }),
  }))
  const text = (value: string, offsetY: number, bold = false) => new Style({
    zIndex: grid ? 1 : 11,
    text: new Text({
      text: value, font: (bold ? '600 ' : '') + '14px Microsoft YaHei,Segoe UI Emoji,sans-serif', offsetY,
      fill: new Fill({ color: '#17211e' }), stroke: new Stroke({ color: '#fff', width: 4 }), overflow: true, textAlign: 'center',
    }),
  })
  if (grid) {
    const extent = (feature.get('geometry') as Geometry).getExtent()
    const label = text(item.name, 12, true)
    label.setGeometry(new Point([(extent[0]! + extent[2]!) / 2, extent[3]!]))
    styles.push(label)
  } else if (selected || resolution < 5 || printTopic !== undefined) {
    styles.push(text(item.name, -18, true))
    if (selected || resolution < 2.5 || printTopic !== undefined) {
      for (const [index, use] of (item.uses ?? []).entries()) {
        const suffix = use.name === use.purposeName ? '' : ' · ' + use.name
        styles.push(text(use.icon + ' ' + use.purposeName + suffix, 8 + index * 23))
      }
    }
  }
  return styles
}
function refreshFeatures() {
  const obsolete = new Map(source.getFeatures().map(f => [String(f.getId()), f]))
  const additions: Feature<Geometry>[] = []
  for (const item of props.features) {
    if (item.disabled) continue
    const key = item.kind + ':' + item.id
    const current = obsolete.get(key)
    if (!current) {
      const f = new Feature<Geometry>({ geometry: geometry(toRaw(item.shape)), record: item })
      f.setId(key)
      additions.push(f)
    } else {
      obsolete.delete(key)
      const previous = current.get('record') as MapFeature
      if (item === previous) continue
      if (item.revision !== previous.revision || (item.shape !== previous.shape &&
        JSON.stringify(toRaw(item.shape)) !== JSON.stringify(toRaw(previous.shape)))) {
        current.setGeometry(geometry(toRaw(item.shape)))
      }
      current.set('record', item, true)
    }
  }
  if (obsolete.size) source.removeFeatures([...obsolete.values()])
  if (additions.length) source.addFeatures(additions)
  refreshViewport()
}
function refreshViewport() {
  const size = map?.getSize()
  if (!map || !size || !size[0] || !size[1]) return
  const view = map.getView()
  const resolution = view.getResolution()
  if (!resolution) return
  const bounds = buffer(view.calculateExtent(size), resolution * 180)
  const obsolete = new Map(display.getFeatures().map(f => [String(f.getId()), f]))
  const additions: Feature<Geometry>[] = []
  const overview = props.immersive && mode.value === 'view' && (view.getZoom() ?? 16) < 15
  const cellSize = resolution * 50
  const groups = new Map<string, Feature<Geometry>[]>()
  function sync(key: string, g: Geometry, attributes: Record<string, unknown>) {
    const current = obsolete.get(key)
    if (current) {
      obsolete.delete(key)
      if (current.getGeometry() !== g) current.setGeometry(g)
      current.setProperties(attributes)
    } else {
      const f = new Feature<Geometry>({ geometry: g, ...attributes })
      f.setId(key)
      additions.push(f)
    }
  }
  function show(feature: Feature<Geometry>) {
    const record = feature.get('record') as MapFeature
    const g = feature.getGeometry()!
    const simplified = mode.value === 'view' && record.id !== props.selectedId && !(g instanceof Point)
      && resolution! > 1 ? g.simplify(resolution! * 0.6) : g
    sync(String(feature.getId()), simplified, { record })
  }
  for (const feature of source.getFeaturesInExtent(bounds)) {
    const record = feature.get('record') as MapFeature
    const extent = feature.getGeometry()!.getExtent()
    if (!overview || record.kind !== 'point' || record.id === props.selectedId || highlighted.value.has(record.id)
      || Math.max(getWidth(extent), getHeight(extent)) > cellSize * 0.7) {
      show(feature)
      continue
    }
    // World-anchored cells remain stable while the map is panned or rotated.
    const center = getCenter(extent)
    const key = 'cluster:' + Math.floor(center[0]! / cellSize) + ':' + Math.floor(center[1]! / cellSize)
    const group = groups.get(key)
    if (group) group.push(feature)
    else groups.set(key, [feature])
  }
  for (const [key, members] of groups) {
    if (members.length === 1) { show(members[0]!); continue }
    let x = 0, y = 0, clusterColor = ''
    for (const f of members) {
      const center = getCenter(f.getGeometry()!.getExtent())
      x += center[0]!; y += center[1]!
      const { color } = mapSymbol(props.topic, f.get('record') as MapFeature)
      clusterColor = clusterColor && color !== clusterColor ? '#334155' : color
    }
    sync(key, new Point([x / members.length, y / members.length]), { clusterSize: members.length, clusterColor })
  }
  if (obsolete.size) {
    display.removeFeatures([...obsolete.values()])
    // A display feature may share a geometry with the long-lived spatial index.
    // Detach its geometry change listener when it leaves the viewport.
    for (const f of obsolete.values()) f.setGeometry(undefined)
  }
  if (additions.length) display.addFeatures(additions)
}
function tileLayer(item: MapLayer, report = false): NativeTileLayer {
  if (item.archive?.error) throw new Error(item.archive.error)
  const controller = new AbortController()
  const { signal } = controller
  const url = '/api/map/tiles/' + encodeURIComponent(item.id) + '/{z}/{x}/{y}?v=' + encodeURIComponent(item.archive?.version || String(item.cacheVersion ?? 0))
  const zIndex = layerZIndex(item)
  let minZoom = item.minZoom, maxZoom = item.maxZoom
  if (item.archive?.tileType) {
    minZoom = Math.max(minZoom, item.archive.minZoom)
    maxZoom = Math.min(maxZoom, item.archive.maxZoom)
    // If stale settings and the actual archive have no common zoom, use
    // the archive bounds instead of building a permanently empty source.
    if (minZoom > maxZoom) { minZoom = item.archive.minZoom; maxZoom = item.archive.maxZoom }
  }
  const fail = (error: unknown) => {
    if (report && !signal.aborted) setLayerProblem(item, error instanceof Error ? error.message : String(error))
  }
  let layer: NativeTileLayer
  if ((item.archive?.tileType ?? item.tileType) === 'mvt') {
    const format = new MVT()
    const vector = new VectorTileSource({
      url, format, minZoom, maxZoom,
      tileLoadFunction: (tile, address) => {
        const vectorTile = tile as VectorTile<RenderFeature>
        vectorTile.setLoader((extent, _resolution, projection) => {
          void requestTile(address, signal).then(async response => {
            if (response.status === 404) { vectorTile.setState(TileState.ERROR); return }
            if (!response.ok) throw new Error('瓦片 HTTP ' + response.status)
            const data = await response.arrayBuffer()
            if (signal.aborted) return
            vectorTile.setFeatures(format.readFeatures(data, { extent, featureProjection: projection }))
            if (report) clearLayerProblem(item.id)
          }).catch(error => { if (!signal.aborted) { vectorTile.setState(TileState.ERROR); fail(error) } })
        })
      },
    })
    layer = new VectorTileLayer({ source: vector, style: createMvtStyle(item.styleJson), opacity: item.opacity, zIndex, preload: 1 })
  } else {
    const raster = new XYZ({
      url, minZoom, maxZoom, transition: 0, crossOrigin: 'anonymous',
      tileLoadFunction: (tile, address) => {
        const imageTile = tile as ImageTile
        void requestTile(address, signal).then(async response => {
          if (response.status === 404) { imageTile.setState(TileState.ERROR); return }
          if (!response.ok) throw new Error('瓦片 HTTP ' + response.status)
          const blob = await response.blob()
          if (signal.aborted) return
          const image = imageTile.getImage() as HTMLImageElement
          const objectUrl = URL.createObjectURL(blob)
          const cleanup = () => { URL.revokeObjectURL(objectUrl); signal.removeEventListener('abort', cleanup) }
          signal.addEventListener('abort', cleanup, { once: true })
          image.addEventListener('load', () => { cleanup(); if (report && !signal.aborted) clearLayerProblem(item.id) }, { once: true })
          image.addEventListener('error', () => { cleanup(); fail(new Error('图片瓦片无法解码')) }, { once: true })
          image.src = objectUrl
        }).catch(error => { if (!signal.aborted) { imageTile.setState(TileState.ERROR); fail(error) } })
      },
    })
    if (report) configureDeepRaster(raster, {
      getDepth: () => props.loadDepth ?? 0,
      getResolution: () => map?.getView().getResolution(),
      getPixelRatio: () => map?.getPixelRatio() ?? 1,
    })
    layer = new TileLayer({ source: raster, opacity: item.opacity, zIndex,
      preload: report ? rasterPreload(props.loadDepth ?? 0) : 0 })
  }
  tileControllers.set(layer, controller)
  return layer
}
function refreshLayers(layers: MapLayer[] = props.layers) {
  if (!map) return
  const validIds = new Set(layers.map(layer => layer.id))
  for (const [id, entry] of tiles) {
    if (validIds.has(id)) continue
    disposeEntry(entry)
    tiles.delete(id); clearLayerProblem(id)
  }
  for (const item of [...layers].sort((a, b) => a.sortOrder - b.sortOrder)) {
    const signature = JSON.stringify({
      folder: item.folder, scheme: item.scheme, minZoom: item.minZoom, maxZoom: item.maxZoom,
      tileType: item.tileType, styleJson: item.styleJson, cacheVersion: item.cacheVersion,
      archive: item.archive, styleDirectory: item.styleDirectory, styleUrl: item.styleUrl,
    })
    const existing = tiles.get(item.id)
    try {
      if (existing?.signature !== signature) {
        if (existing) { disposeEntry(existing); tiles.delete(item.id) }
        if (item.archive?.error) {
          if (item.enabled) setLayerProblem(item, item.archive.error)
          else clearLayerProblem(item.id)
          continue
        }
        const layer = tileLayer(item, true)
        layer.setVisible(item.enabled)
        map.addLayer(layer)
        const entry: LayerEntry = { layer, signature, item }
        tiles.set(item.id, entry)
        clearLayerProblem(item.id)
        void upgradeStyle(entry)
      } else {
        existing.item = item
        applyLayerSettings(existing.layer, item)
        if (existing.candidate) applyLayerSettings(existing.candidate, item)
        if (existing.layer instanceof TileLayer) existing.layer.setPreload(rasterPreload(props.loadDepth ?? 0))
        if (!item.enabled) {
          cancelStyled(existing); clearLayerProblem(item.id)
        } else void upgradeStyle(existing)
      }
    } catch (error) { if (item.enabled) setLayerProblem(item, String(error)) }
  }
}
async function retryLayers() {
  if (!map) return
  try {
    const latest = await $fetch<MapLayer[]>('/api/map/layers', { retry: 1 })
    if (!map) return
    // Keep visibility and working layers; reconstruct failed sources. This
    // also works in embedded map dialogs whose parent does not handle reload.
    const current = props.layers.flatMap(item => {
      const fresh = latest.find(layer => layer.id === item.id)
      return fresh ? [{ ...fresh, enabled: item.enabled }] : []
    })
    for (const [id, entry] of tiles) {
      if (!layerProblems.value[id] && entry.styleState !== 'failed') continue
      disposeEntry(entry); tiles.delete(id)
    }
    refreshLayers(current)
    emit('reloadLayers', latest)
  } catch { /* Keep existing layers and the retry control available. */ }
}
function clearInteractions() {
  sketching.value = false; vertices.value = 0
  if (!map) return
  if (draw) map.removeInteraction(draw); if (modify) map.removeInteraction(modify)
  snaps.forEach(x => map!.removeInteraction(x)); snaps = []; draw = undefined; modify = undefined
}
function addSnap() {
  if (!map || !snapEnabled.value) return
  for (const s of [source, editing]) { const snap = new Snap({ source: s, pixelTolerance: 14 }); snaps.push(snap); map.addInteraction(snap) }
}
function publishShape() {
  const values=editing.getFeatures().map(f=>readShape(f.getGeometry()!))
  if(values.length===1){shape.value=values[0]!;return}
  const areas=values.flatMap(value=>value.type==='MultiPolygon'?value.areas??[]:value.type==='Polygon'?[value.coordinates]:[])
  if(areas.length)shape.value={type:'MultiPolygon',coordinates:areas[0]!,areas}
}
// Measurements and selection footprints never enter the saved shape model.
function clearTool() {
  if (!toolKind) return
  toolKind = undefined
  clearInteractions()
  toolSource.clear()
  emit('toolCancel')
}
function beginTool(kind: MapTool) {
  if (!map || mode.value !== 'view' || shape.value || sketching.value) return false
  clearInteractions()
  toolSource.clear()
  toolKind = kind
  toolVertices = 0
  const interaction = new Draw({
    type: kind === 'box' ? 'Circle' : kind === 'line' ? 'LineString' : 'Polygon',
    geometryFunction: kind === 'box' ? createBox() : undefined,
    stopClick: true,
  })
  interaction.on('drawstart', event => {
    toolVertices = 1
    event.feature.getGeometry()?.on('change', change => {
      const sketch = change.target
      if (sketch instanceof LineString) toolVertices = sketch.getCoordinates().length - 1
      if (sketch instanceof Polygon) toolVertices = sketch.getCoordinates()[0]!.length - 2
    })
  })
  interaction.on('drawabort', () => { toolVertices = 0 })
  interaction.on('drawend', event => {
    const g = event.feature.getGeometry()
    const path = g instanceof LineString ? g.getCoordinates() : g instanceof Polygon ? g.getCoordinates()[0] : undefined
    if (!path || draw !== interaction) return
    toolSource.addFeature(event.feature)
    map?.removeInteraction(interaction)
    draw = undefined
    emit('toolResult', { kind, coordinates: path.map(xy => toLonLat(xy)) })
  })
  draw = interaction
  map.addInteraction(interaction)
  return true
}
function undoTool() {
  if (toolKind && toolKind !== 'box') draw?.removeLastPoint()
}
function finishTool() {
  if (!toolKind || !draw || toolKind === 'box' || toolVertices < (toolKind === 'line' ? 2 : 3)) return false
  draw.finishDrawing()
  return true
}
function start(type: 'Point' | 'Polygon') {
  if (!map) return
  if ((shape.value || sketching.value) && !window.confirm('重新标记会放弃当前未保存的位置，继续吗？')) return
  clearTool()
  emit('begin');clearInteractions();editing.clear();shape.value=null;mode.value=type
  draw=new Draw({source:editing,type})
  draw.on('drawstart', event => { sketching.value = true; vertices.value = 0; event.feature.getGeometry()?.on('change', e => { const g = e.target as Polygon; if (type === 'Polygon') vertices.value = Math.max(0, g.getCoordinates()[0]!.length - 2) }) })
  draw.on('drawabort', () => { sketching.value = false; vertices.value = 0 })
  draw.on('drawend',()=>{sketching.value=false;vertices.value=0;window.setTimeout(()=>{publishShape();if(type==='Point')startEdit()},0)})
  map.addInteraction(draw);addSnap()
}
function startEdit() {
  if (!map) return
  clearInteractions(); mode.value = 'edit'
  modify = new Modify({ source: editing, pixelTolerance: 14, condition: event => !(event.originalEvent instanceof PointerEvent && event.originalEvent.ctrlKey) })
  modify.on('modifyend', publishShape)
  map.addInteraction(modify); addSnap()
}
function cancel() { clearTool(); clearInteractions(); editing.clear(); shape.value = null; mode.value = 'view' }
function edit(value: GeoShape) { const copy = structuredClone(toRaw(value)); cancel(); shape.value = copy; editing.addFeature(new Feature(geometry(copy))); startEdit() }
function locate(lon: number, lat: number) { map?.getView().animate({ center: fromLonLat([lon, lat]), zoom: Math.max(map.getView().getZoom() ?? 16, 17), duration: 250 }) }
function focus(value: GeoShape) { if (!map) return; map.getView().fit(geometry(value).getExtent(), { padding: props.focusPadding ?? [60,60,60,60], maxZoom: 18, duration: 200 }) }

function getExportSize(): [number, number] {
  const size = map?.getSize() ?? [0, 0]
  return [size[0] ?? 0, size[1] ?? 0]
}
function composite(target: HTMLCanvasElement, host: HTMLElement) {
  const context = target.getContext('2d')
  if (!context) throw new Error('无法创建地图渲染画布')
  context.fillStyle = '#e6e9e5'
  context.fillRect(0, 0, target.width, target.height)
  const canvases = host.querySelectorAll<HTMLCanvasElement>('.ol-layer canvas, canvas.ol-layer, .maplibregl-canvas')
  for (const canvas of canvases) {
    if (!canvas.width || !canvas.height) continue
    const opacity = canvas.parentElement?.style.opacity || canvas.style.opacity || '1'
    context.globalAlpha = Number(opacity)
    const matrix = canvas.style.transform.match(/^matrix\(([^)]+)\)$/)
    if (matrix) {
      const values = matrix[1]!.split(',').map(Number)
      if (values.length === 6 && values.every(Number.isFinite))
        context.setTransform(values[0]!, values[1]!, values[2]!, values[3]!, values[4]!, values[5]!)
      else context.setTransform(1, 0, 0, 1, 0, 0)
    } else context.setTransform(target.width / canvas.width, 0, 0, target.height / canvas.height, 0, 0)
    context.drawImage(canvas, 0, 0)
  }
  context.setTransform(1, 0, 0, 1, 0, 0)
  context.globalAlpha = 1
}
async function exportImage(options: {
  scale: number; partitions: number; layerIds: string[]; markers: boolean; grids: boolean
  title?: string; signal?: AbortSignal; onProgress?: (done: number, total: number) => void
}) {
  if (!map) throw new Error('地图尚未加载')
  const liveMap = map
  const [width, height] = getExportSize()
  const scale = options.scale, partitions = options.partitions
  if (!Number.isInteger(scale) || scale < 1 || scale > 8 || !Number.isInteger(partitions) || partitions < 1 || partitions > 8)
    throw new Error('倍率或分区参数不正确')
  const resultWidth = Math.round(width * scale), resultHeight = Math.round(height * scale)
  if (!width || !height || resultWidth * resultHeight > 100_000_000 || resultWidth > 32767 || resultHeight > 32767)
    throw new Error('导出分辨率过大')
  const bleed = 64
  // Two offscreen buffers (OpenLayers and compositing), plus the final canvas;
  // reject oversize jobs before allocating hundreds of megabytes on phones.
  const partWidth = Math.ceil(resultWidth / partitions) + 2 * bleed
  const partHeight = Math.ceil(resultHeight / partitions) + 2 * bleed
  const peakBytes = 4 * (resultWidth * resultHeight + partWidth * partHeight * 3)
  const maxBytes = window.innerWidth < 768 ? 160 * 1024 * 1024 : 700 * 1024 * 1024
  if (peakBytes > maxBytes) throw new Error('预计导出内存约 ' + Math.ceil(peakBytes / 1048576) + ' MiB，超过当前设备的安全限额，请调低倍率或增加分区')
  const checkCanceled = () => { if (options.signal?.aborted) throw new Error('已取消地图导出') }
  checkCanceled()

  const view = liveMap.getView()
  if (view.getAnimating() || view.getInteracting()) {
    await new Promise<void>((resolve, reject) => {
      let key: EventsKey | undefined
      const cleanup = () => { if(key)unByKey(key);window.clearTimeout(timeout);options.signal?.removeEventListener('abort',cancel) }
      const cancel = () => { cleanup();reject(new Error('已取消地图导出')) }
      const timeout = window.setTimeout(() => {cleanup();reject(new Error('地图仍在移动，请停止拖动后重试导出'))}, 10000)
      key = liveMap.once('moveend', () => {cleanup();resolve()})
      options.signal?.addEventListener('abort',cancel,{once:true})
      if(options.signal?.aborted)cancel()
    })
  }
  checkCanceled()
  liveMap.renderSync()
  const resolution = view.getResolution(), rotation = view.getRotation()
  if (!resolution) throw new Error('地图分辨率不可用')
  const midX = width / 2, midY = height / 2
  const origin = liveMap.getCoordinateFromPixel([midX, midY])
  const unitX = liveMap.getCoordinateFromPixel([midX + 1, midY])
  const unitY = liveMap.getCoordinateFromPixel([midX, midY + 1])
  if (!origin || !unitX || !unitY) throw new Error('地图变换不可用')
  const mapCenterForPixel = (x: number, y: number): [number, number] => {
    const dx = x - midX, dy = y - midY
    return [
      origin[0]! + dx * (unitX[0]! - origin[0]!) + dy * (unitY[0]! - origin[0]!),
      origin[1]! + dx * (unitX[1]! - origin[1]!) + dy * (unitY[1]! - origin[1]!),
    ]
  }
  const selectedLayers = props.layers.filter(x => options.layerIds.includes(x.id)).sort((a, b) => a.sortOrder - b.sortOrder)
  const tileLoads = new Map(selectedLayers.map(layer => [layer.id, { success: 0, error: 0, requested: 0 }]))
  const printTopic = props.topic
  const title = options.title?.trim() || (printTopic === 'base' || !options.markers
    ? '社区地图' : mapTopics.find(x => x.value === printTopic)?.label ?? '社区地图')
  const metersPerPixel = getPointResolution(view.getProjection(), resolution / scale, origin, 'm')
  const printBounds = [
    origin[0]! - midX * resolution, origin[1]! - midY * resolution,
    origin[0]! + midX * resolution, origin[1]! + midY * resolution,
  ]
  const selectedFeatures: Feature<Geometry>[] = []
  const legendRecords: MapFeature[] = []
  for (const item of props.exportFeatures ?? props.features) {
    if (item.disabled || !(item.kind === 'grid' ? options.grids : options.markers)) continue
    const g = geometry(toRaw(item.shape))
    // Clip against the actual rotated page, not just its bounding rectangle.
    const pageGeometry = rotation ? g.clone() : g
    if (rotation) pageGeometry.rotate(-rotation, origin)
    if (!pageGeometry.intersectsExtent(printBounds)) continue
    selectedFeatures.push(new Feature<Geometry>({ geometry: g, record: item }))
    legendRecords.push(item)
  }
  const legend = mapLegend(printTopic, legendRecords)
  const total = partitions * partitions
  options.onProgress?.(0, total)
  const result = document.createElement('canvas')
  result.width = resultWidth;result.height = resultHeight
  const context = result.getContext('2d')
  if (!context) throw new Error('无法创建地图导出画布')
  const part = document.createElement('canvas')
  const host = document.createElement('div')
  host.style.cssText = 'position:fixed;left:-100000px;top:0;pointer-events:none'
  document.body.appendChild(host)
  let exportMap: OLMap | undefined
  const exportTiles: BaseTileLayer[] = []
  const styledExports = new Map<MapLibreLayer, MapLayer>()
  const exportStyleAbort = new AbortController()
  const cancelStyles = () => exportStyleAbort.abort()
  options.signal?.addEventListener('abort', cancelStyles, { once: true })
  let finished = 0
  const addNativeExportLayer = (item: MapLayer) => {
    const layer = tileLayer(item)
    exportTiles.push(layer)
    const stats = tileLoads.get(item.id)!
    const tileSource = layer.getSource()
    tileSource?.on('tileloadstart', () => {stats.requested++})
    tileSource?.on('tileloadend', () => {stats.success++})
    tileSource?.on('tileloaderror', () => {stats.error++})
    exportMap!.addLayer(layer)
  }
  async function waitStyled(layer: MapLibreLayer) {
    const gl = layer.mapLibreMap
    if (!gl) throw new Error('矢量样式无法初始化')
    const deadline = Date.now() + 20000
    while (Date.now() < deadline) {
      checkCanceled()
      if (gl.loaded() && gl.areTilesLoaded()) { gl.redraw(); return }
      await new Promise<void>(resolve => setTimeout(resolve, 60))
    }
    throw new Error('矢量样式渲染超时')
  }
  try {
    // Reuse one map and the same tile sources/feature index for all N² pieces.
    const featureSource = new VectorSource<Feature<Geometry>>()
    featureSource.addFeatures(selectedFeatures)
    host.style.width = partWidth + 'px'
    host.style.height = partHeight + 'px'
    const exportView = new View({projection:view.getProjection(),center:mapCenterForPixel(0,0),resolution:resolution/scale,rotation})
    exportMap = new OLMap({
      target:host,pixelRatio:1,controls:[],interactions:[],view:exportView,
      layers:[new VectorLayer({source:featureSource,style:(f, res) => featureStyle(f, res, printTopic),zIndex:100,declutter:false})],
    })
    for (const item of selectedLayers) {
      if (item.archive?.error) continue
      checkCanceled()
      if (item.styleUrl && (item.archive?.tileType ?? item.tileType) === 'mvt') {
        let layer: MapLibreLayer | undefined
        try {
          const { externalVectorStyle } = await import('~/utils/mapStyle.client')
          layer = (await externalVectorStyle(item.styleUrl, exportStyleAbort.signal, true)).layer
          layer.setZIndex(layerZIndex(item)); layer.setOpacity(item.opacity)
          exportMap.addLayer(layer)
          const gl = layer.mapLibreMap
          if (!gl) throw new Error('矢量样式无法初始化')
          const stats = tileLoads.get(item.id)!
          gl.on('sourcedataloading', event => { if (event.coord) stats.requested++ })
          gl.on('sourcedata', event => { if (event.coord && event.tile?.state === 'loaded') stats.success++ })
          gl.on('error', () => { stats.error++ })
          styledExports.set(layer, item); exportTiles.push(layer)
          continue
        } catch {
          if (layer) removeBaseLayer(layer, exportMap)
          checkCanceled()
          tileLoads.get(item.id)!.error++
        }
      }
      addNativeExportLayer(item)
    }
    for(let row=0;row<partitions;row++){
      for(let column=0;column<partitions;column++){
        checkCanceled()
        const x=Math.round(resultWidth*column/partitions),y=Math.round(resultHeight*row/partitions)
        const nextX=Math.round(resultWidth*(column+1)/partitions),nextY=Math.round(resultHeight*(row+1)/partitions)
        const widthPart=nextX-x,heightPart=nextY-y
        host.style.width=(widthPart+2*bleed)+'px'
        host.style.height=(heightPart+2*bleed)+'px'
        exportMap.updateSize()
        exportView.setCenter(mapCenterForPixel((x+widthPart/2)/scale,(y+heightPart/2)/scale))
        const activeMap=exportMap
        await new Promise<void>((resolve,reject)=>{
          let key: EventsKey | undefined
          const cleanup=()=>{if(key)unByKey(key);window.clearTimeout(timeout);options.signal?.removeEventListener('abort',cancel)}
          const cancel=()=>{cleanup();reject(new Error('已取消地图导出'))}
          const timeout=window.setTimeout(()=>{cleanup();reject(new Error('地图渲染超时'))},30000)
          key=activeMap.once('rendercomplete',()=>{cleanup();resolve()})
          options.signal?.addEventListener('abort',cancel,{once:true})
          if(options.signal?.aborted){cancel();return}
          activeMap.renderSync()
        })
        checkCanceled()
        // OL rendercomplete does not include the WebGL tile pipeline. Wait
        // for styled maps too, and retain the buffer for canvas composition.
        const styleResults = await Promise.allSettled([...styledExports.keys()].map(waitStyled))
        const styled = [...styledExports.entries()]
        let downgraded = false
        for (let i = 0; i < styleResults.length; i++) {
          if (styleResults[i]?.status !== 'rejected') continue
          checkCanceled()
          const [layer, item] = styled[i]!
          styledExports.delete(layer)
          exportTiles.splice(exportTiles.indexOf(layer), 1)
          removeBaseLayer(layer, exportMap)
          tileLoads.get(item.id)!.error++
          addNativeExportLayer(item)
          downgraded = true
        }
        if (downgraded) {
          await new Promise<void>((resolve, reject) => {
            const key = activeMap.once('rendercomplete', () => { clearTimeout(timer); resolve() })
            const timer = setTimeout(() => { unByKey(key); reject(new Error('地图渲染超时')) }, 30000)
            activeMap.renderSync()
          })
        }
        checkCanceled()
        part.width=widthPart+2*bleed;part.height=heightPart+2*bleed
        composite(part,host)
        context.drawImage(part,bleed,bleed,widthPart,heightPart,x,y,widthPart,heightPart)
        options.onProgress?.(++finished,total)
        // Allow UI progress and cancellation to be processed between partitions.
        await new Promise<void>(resolve=>window.setTimeout(resolve,0))
      }
    }
  } finally {
    cancelStyles()
    options.signal?.removeEventListener('abort', cancelStyles)
    for (const layer of exportTiles) removeBaseLayer(layer, exportMap)
    exportMap?.setTarget(undefined)
    exportMap?.dispose()
    host.remove()
    part.width=0;part.height=0
  }
  checkCanceled()
  const missing=selectedLayers.flatMap(item=>{
    const stats=tileLoads.get(item.id)!
    if(stats.success===0)return [item.name+'：未成功加载瓦片（请求 '+stats.requested+'，失败 '+stats.error+'）']
    if(stats.error>0)return [item.name+'：部分瓦片缺失（成功 '+stats.success+'，失败 '+stats.error+'）']
    return []
  })
  if(missing.length&&!window.confirm('底图不完整：\n'+missing.join('\n')+'\n是否仍导出已成功渲染的部分？'))
    throw new Error('已取消缺失底图的导出，请检查图层目录或覆盖范围')
  checkCanceled()
  drawMapDetails(context, { title, legend, rotation, metersPerPixel, scale })
  const blob=await new Promise<Blob>((resolve,reject)=>result.toBlob(value=>value?resolve(value):reject(new Error('地图图片生成失败')),'image/png'))
  const url=URL.createObjectURL(blob)
  const anchor=document.createElement('a')
  try {
    anchor.href=url;anchor.download='社区地图.png';document.body.appendChild(anchor);anchor.click()
  } finally {anchor.remove();window.setTimeout(()=>URL.revokeObjectURL(url),1000);result.width=0;result.height=0}
}
function bounds() { if (!map) return; const ext = map.getView().calculateExtent(map.getSize()); const sw = toLonLat([ext[0]!,ext[1]!]), ne = toLonLat([ext[2]!,ext[3]!]); return { west: Math.max(-180,sw[0]!), south: Math.max(-85,sw[1]!), east: Math.min(180,ne[0]!), north: Math.min(85,ne[1]!), zoom: Math.round(map.getView().getZoom() ?? 16) } }

defineExpose({ beginTool, undoTool, finishTool, start, cancel, edit, locate, focus, bounds, getExportSize, exportImage })
watch(() => props.features, refreshFeatures, { deep: 1 })
watch(() => props.layers, () => refreshLayers(), { deep: true })
watch(() => props.loadDepth, () => {
  refreshLayers()
  map?.render()
})
watch([() => props.topic, () => props.selectedId, highlighted, mode], () => {
  refreshViewport()
  display.changed()
})
watch(snapEnabled, () => { snaps.forEach(x => map?.removeInteraction(x)); snaps = []; if (mode.value !== 'view') addSnap() })
watch(element, target => {
  if (!target || map) return
  const editStyle = new Style({
    fill: new Fill({ color: '#f59e0b30' }), stroke: new Stroke({ color: '#d97706', width: 3 }),
    image: new Circle({ radius: 7, fill: new Fill({ color: '#d97706' }), stroke: new Stroke({ color: '#fff', width: 2 }) })
  })
  const initial = initialMapView()
  map = new OLMap({
    target,
    view: new View({ center: fromLonLat([initial.longitude, initial.latitude]), zoom: initial.zoom, minZoom: 3, maxZoom: 22 }),
    controls: [],
    interactions: defaultInteractions({ altShiftDragRotate: false }).extend([new DragRotate({
      condition: event => event.originalEvent instanceof PointerEvent &&
        event.originalEvent.pointerType === 'mouse' && event.originalEvent.button === 0 &&
        event.originalEvent.ctrlKey && !event.originalEvent.altKey &&
        !event.originalEvent.shiftKey && !event.originalEvent.metaKey,
    })]),
    layers: [new VectorLayer({ source: display, style: featureStyle, zIndex: 100 }), new VectorLayer({ source: editing, zIndex: 101, style: editStyle }),
      new VectorLayer({ source: toolSource, zIndex: 102, style: new Style({
        stroke: new Stroke({ color: '#155eef', width: 3, lineDash: [8, 4] }), fill: new Fill({ color: '#155eef20' }),
      }) })]
  })
  map.getView().on('change:rotation', () => { rotation.value = map?.getView().getRotation() ?? 0 })
  map.on('moveend', () => { rememberMapView(); refreshViewport() })
  map.on('singleclick', event => {
    if (mode.value !== 'view' || (toolKind && draw)) return
    const f = map!.forEachFeatureAtPixel(event.pixel, f => f.get('record') || f.get('clusterSize') ? f : undefined, { hitTolerance: 8 })
    if (f?.get('clusterSize')) {
      const view = map!.getView()
      const center = (f.get('geometry') as Point).getCoordinates()
      view.animate({ center, zoom: Math.min(16, (view.getZoom() ?? 14) + 2), duration: 250 })
      return
    }
    const record = f?.get('record') as MapFeature | undefined
    if (record) emit('choose', record)
    emit('coordinate', toLonLat(event.coordinate))
  })
  map.on('dblclick',event=>{
    if(mode.value!=='view'||(toolKind&&draw))return
    const feature=map!.forEachFeatureAtPixel(event.pixel,f=>{const record=f.get('record') as MapFeature|undefined;return record&&record.shape.type!=='Point'?f:undefined},{hitTolerance:8})
    const record=feature?.get('record') as MapFeature|undefined
    if(record){event.preventDefault();emit('edit',record)}
  })
  refreshFeatures(); refreshLayers()
  emit('ready')
  if (!props.editable && props.features.length === 1) focus(props.features[0]!.shape)
  resizing = new ResizeObserver(() => { map?.updateSize(); refreshViewport() }); if (element.value) resizing.observe(element.value)
}, { flush: 'post' })
onBeforeUnmount(() => {
  rememberMapView()
  resizing?.disconnect()
  for (const entry of tiles.values()) disposeEntry(entry)
  tiles.clear(); map?.setTarget(undefined); map?.dispose(); map = undefined
})
</script>
<template>
  <div class="offline-map-wrap" :class="{immersive}">
    <div v-if="editable" class="map-tools">
      <UButton label="标点" icon="i-lucide-map-pin" :variant="mode === 'Point' ? 'solid' : 'outline'" :disabled="mode==='Point'" @click="start('Point')" />
      <UButton label="画区域" icon="i-lucide-square" :variant="mode === 'Polygon' ? 'solid' : 'outline'" :disabled="mode==='Polygon'" @click="start('Polygon')" />
      <template v-if="mode !== 'view'">
        <UButton v-if="mode === 'Polygon'" label="撤回一点" color="neutral" variant="outline" :disabled="!sketching" @click="draw?.removeLastPoint()" />
        <UButton v-if="mode === 'Polygon'" label="结束当前区域" color="neutral" variant="outline" :disabled="vertices < 3" @click="draw?.finishDrawing()" />
        <UButton label="放弃标记" color="neutral" variant="ghost" @click="cancel" />
        <UCheckbox v-model="snapEnabled" label="吸附边界" />
      </template>
      <span v-if="mode === 'edit'" class="text-sm text-muted">{{ shape?.type === 'MultiPolygon' ? `${shape.areas?.length} 个区域 · ` : '' }}拖动节点调整</span>
    </div>
    <div ref="mapElement" class="offline-map" :style="{ height }" tabindex="0" aria-label="社区地图（Ctrl + 拖动旋转）" />
    <div v-if="layerErrors.length" class="map-layer-hint" role="status" :title="layerErrors.join('\n')"><span>{{ layerErrors.length }} 个图层加载异常</span><button type="button" @click="retryLayers">重试</button></div>
    <button v-if="isRotated" class="map-north" type="button" aria-label="恢复正北方向" title="恢复正北方向" @click="resetNorth">N ↑</button>
  </div>
</template>
<style scoped>
.map-layer-hint{position:absolute;left:12px;bottom:12px;z-index:5;display:flex;gap:8px;align-items:center;max-width:calc(100% - 80px);padding:6px 10px;background:white;border-radius:8px;font-size:12px;box-shadow:0 2px 10px #17211e24}.map-layer-hint button{color:var(--ui-primary);text-decoration:underline;cursor:pointer}
.offline-map-wrap{position:relative;background:#e6e9e5;border:1px solid var(--border);border-radius:10px;overflow:hidden}.map-tools{display:flex;align-items:center;gap:8px;flex-wrap:wrap;padding:10px;background:white}.offline-map{width:100%;min-height:300px;background:repeating-linear-gradient(45deg,#e5e8e4,#e5e8e4 10px,#e0e4df 10px,#e0e4df 20px)}
 .map-north{position:absolute;right:14px;bottom:60px;z-index:5;width:36px;height:36px;border-radius:8px;background:white;color:#17211e;border:1px solid #dfe5e0;font-size:13px;font-weight:700;box-shadow:0 3px 15px #17211e24;cursor:pointer}
.immersive{height:100%;border:0;border-radius:0}.immersive .offline-map{height:100%!important}.immersive .map-tools{position:absolute;z-index:4;top:14px;right:14px;max-width:min(670px,calc(100% - 400px));border-radius:12px;box-shadow:0 3px 18px #17211e24}@media(max-width:900px){.immersive .map-tools{top:68px;left:12px;right:auto;max-width:calc(100% - 24px);gap:5px;padding:7px}}
</style>
