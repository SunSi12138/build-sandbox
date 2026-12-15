interface DraftScope {
  pointId: string
  pointMode: 'regular' | 'temporary'
  scope: { useId: string; inspectionTypeId: string }
  planId: string
}
interface InspectionEntry {
  pointId: string
  useId: string
  typeId: string
  planId: string
}

export function inspectionPlanId(returnTo: string) {
  if (!returnTo.startsWith('/plans?')) return ''
  return new URLSearchParams(returnTo.slice('/plans?'.length)).get('plan') ?? ''
}

// A bare "continue draft" link has no requested scope. Entering from a
// specific place without a useId, however, targets the whole place.
export function inspectionDraftConflicts(draft: DraftScope, entry: InspectionEntry) {
  const differences: string[] = []
  if (entry.pointId && (draft.pointMode !== 'regular' || draft.pointId !== entry.pointId)) differences.push('场所')
  if ((entry.pointId || entry.useId) && draft.scope.useId !== entry.useId) differences.push('检查对象')
  if (entry.typeId && draft.scope.inspectionTypeId !== entry.typeId) differences.push('检查类型')
  if (entry.planId && draft.planId !== entry.planId) differences.push('检查计划')
  return differences
}
