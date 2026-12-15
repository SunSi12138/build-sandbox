import type { MapFeature } from '../types/community'

export type MapTopic = 'base' | 'purpose' | 'inspection' | 'overdue' | 'rectification'
export const mapTopics: { label: string; value: MapTopic }[] = [
  { label: '常规地图', value: 'base' },
  { label: '场所用途', value: 'purpose' },
  { label: '排查情况', value: 'inspection' },
  { label: '逾期问题', value: 'overdue' },
  { label: '整改进度', value: 'rectification' },
]

export interface MapLegendItem { label: string; color: string }

// Derive the hue from the category, so filtering or reordering places never
// changes an existing category's color. Return hex to support polygon opacity.
function purposeColor(name: string) {
  let hash = 0
  for (const ch of name) hash = (Math.imul(hash, 31) + ch.codePointAt(0)!) >>> 0
  const hue = hash % 360
  const channel = (offset: number) => {
    const k = (offset + hue / 30) % 12
    const lightness = 0.41 - 0.285 * Math.max(-1, Math.min(k - 3, 9 - k, 1))
    return Math.round(255 * lightness).toString(16).padStart(2, '0')
  }
  return '#' + channel(0) + channel(8) + channel(4)
}

export function mapSymbol(topic: MapTopic, point: MapFeature): MapLegendItem {
  if (point.kind === 'grid') return { label: '网格边界', color: point.color || '#64748b' }
  switch (topic) {
    case 'purpose': {
      const purposes = new Set(point.uses?.map(use => use.purposeName).filter(Boolean))
      if (purposes.size > 1) return { label: '多种用途', color: '#5b21b6' }
      const label = purposes.values().next().value
      if (!label || label === '未分类') return { label: '未分类', color: '#64748b' }
      return { label, color: purposeColor(label) }
    }
    case 'inspection':
      if (point.lastInspectionDate) return { label: '已排查', color: '#087f70' }
      if (point.inspectionCount) return { label: '仅有未完成记录', color: '#b45309' }
      return { label: '未排查', color: '#64748b' }
    case 'overdue':
      if (point.overdueCount) return { label: '有逾期问题', color: '#be123c' }
      if (point.openIssues) return { label: '未办结未逾期', color: '#b45309' }
      return { label: '无待处理问题', color: '#087f70' }
    case 'rectification':
      if (point.awaitingReview && point.awaitingReview < point.openIssues) return { label: '待整改及复核', color: '#7e22ce' }
      if (point.awaitingReview) return { label: '待复核', color: '#2563eb' }
      if (point.openIssues) return { label: '待整改', color: '#c2410c' }
      if (point.issueCount) return { label: '已办结', color: '#087f70' }
      return { label: '无问题记录', color: '#64748b' }
    case 'base':
      return { label: '场所', color: point.color || '#087f70' }
  }
}

export function mapLegend(topic: MapTopic, features: MapFeature[]): MapLegendItem[] {
  const symbols = new Map<string, MapLegendItem>()
  for (const feature of features) {
    if (feature.disabled) continue
    const symbol = mapSymbol(topic, feature)
    const previous = symbols.get(symbol.label)
    if (previous && previous.color !== symbol.color) {
      // Custom base colors are chosen per feature, not per category.
      symbols.set(symbol.label, { label: symbol.label + '（自定颜色）', color: '#475569' })
    } else if (!previous) {
      symbols.set(symbol.label, symbol)
    }
  }
  return Array.from(symbols.values()).sort((a, b) => a.label.localeCompare(b.label, 'zh-CN'))
}
