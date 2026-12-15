import type { PointDetailDto } from '~/types/api'

// The point endpoint sorts by inspection date and then newest insertion.
// Use the inspection record for business identity, never a name match.
export function inspectionHistory(detail: PointDetailDto, useId: string, typeId: string, date: string) {
  const inspections = detail.inspections.filter(row => !row.voided && row.pointId === detail.point.id && (!useId || row.useId === useId))
  const previous = inspections.find(row => (!typeId || row.inspectionTypeId === typeId) && (!date || row.date <= date))
  const byId = new Map(inspections.map(row => [row.id, row]))
  // A new checklist must not hide outstanding work from other checklists.
  const open = detail.openIssues.flatMap(issue => {
    const inspection = byId.get(issue.inspectionId)
    return inspection && issue.pointId === detail.point.id && !issue.voided && issue.status !== 'closed'
      ? [{ issue, inspection }] : []
  })
  return { previous, open }
}
