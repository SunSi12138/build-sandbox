import type { CommunityRecord, UnitData, UseData } from '../types/community'

export type UnitRecord = CommunityRecord<UnitData>
export type PlaceUse = UseData & { unitId?: string }

export function unitPaths(units: UnitRecord[]) {
  const index = new Map(units.map(item => [item.id, item]))
  const paths = new Map<string, string>()
  for (const item of units) {
    const seen = new Set<string>()
    const parts: string[] = []
    let cursor: UnitRecord | undefined = item
    while (cursor && !seen.has(cursor.id)) {
      seen.add(cursor.id)
      parts.unshift(cursor.name)
      cursor = index.get(cursor.data.parentUnitId ?? '')
    }
    paths.set(item.id, parts.join(' / '))
  }
  return paths
}

export function parentCandidates(units: UnitRecord[], editingId?: string) {
  const children = new Map<string, string[]>()
  for (const item of units) {
    const parent = item.data.parentUnitId
    if (!parent) continue
    if (!children.has(parent)) children.set(parent, [])
    children.get(parent)!.push(item.id)
  }
  const excluded = new Set(editingId ? [editingId] : [])
  for (const id of excluded) {
    for (const child of children.get(id) ?? []) excluded.add(child)
  }
  return units.filter(item => !item.archived && !excluded.has(item.id))
}
