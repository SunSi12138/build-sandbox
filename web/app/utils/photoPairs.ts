import type { InspectionDetailDto, PhotoUploadDto } from '~/types/api'

export function actionPhotos(photos: PhotoUploadDto[]) {
  return {
    photoIds: photos.map(p => p.id),
    photoPairs: photos.flatMap(p => p.sitePhotoId ? [{ photoId: p.id, sitePhotoId: p.sitePhotoId }] : []),
  }
}

export function photoContext(detail: InspectionDetailDto, issueId: string, actionId?: string) {
  const history = detail.issueDetails?.find(entry => entry.issue.id === issueId)?.actions ?? []
  const index = actionId ? history.findIndex(action => action.id === actionId) : history.length
  return {
    sites: detail.photos.filter(photo => photo.phase === 'site' && (photo.issueId === issueId || photo.inspectionId === detail.inspection.id)),
    feedback: history.slice(0, index).reverse().find(action => action.kind === 'feedback')?.photos ?? [],
  }
}
