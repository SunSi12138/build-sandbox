import { setWorkerUrl, type StyleSpecification } from 'maplibre-gl'
import { MapLibreLayer } from '@geoblocks/ol-maplibre-layer'
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?url'
import 'maplibre-gl/dist/maplibre-gl.css'

setWorkerUrl(workerUrl)

export async function loadOfflineVectorStyle(url: string, signal: AbortSignal): Promise<StyleSpecification> {
  const response = await fetch(url, { signal, cache: 'no-store' })
  if (!response.ok) throw new Error('Style HTTP ' + response.status)
  const style = await response.json() as StyleSpecification
  if (style.version !== 8 || !style.sources || !Array.isArray(style.layers)) throw new Error('Invalid vector style')
  if (signal.aborted) throw new DOMException('Aborted', 'AbortError')
  return style
}

function localMapUrl(url: string): string {
  const resolved = new URL(url, window.location.href)
  if (resolved.origin !== window.location.origin || !resolved.pathname.startsWith('/api/map/'))
    throw new Error('Offline map styles must use local map resources')
  return resolved.href
}

export function createStyledVectorLayer(style: StyleSpecification, forExport = false): MapLibreLayer {
  // MapLibre appends .json/.png using new URL(sprite) before transformRequest runs.
  // Resolve only sprite bases here so tile and glyph placeholders stay intact.
  const { sprite } = style
  if (typeof sprite === 'string') style = { ...style, sprite: localMapUrl(sprite) }
  else if (Array.isArray(sprite)) {
    style = { ...style, sprite: sprite.map(item => ({ ...item, url: localMapUrl(item.url) })) }
  }
  return new MapLibreLayer({
    mapLibreOptions: {
      style, localIdeographFontFamily: false,
      ...(forExport ? { pixelRatio: 1, fadeDuration: 0, canvasContextAttributes: { preserveDrawingBuffer: true } } : {}),
      transformRequest: url => ({ url: localMapUrl(url) }),
    },
  })
}

export async function externalVectorStyle(styleUrl: string, signal: AbortSignal, forExport = false) {
  const style = await loadOfflineVectorStyle(styleUrl, signal)
  return { layer: createStyledVectorLayer(style, forExport), release: () => {} }
}
