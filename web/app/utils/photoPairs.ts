import type { InspectionDetailDto, PhotoUploadDto } from '~/types/api'

export function actionPhotos(photos: PhotoUploadDto[]) {
  return {
    photoIds: photos.map(photo => photo.id),
    photoPairs: photos.flatMap(photo => photo.sitePhotoId ? [{ photoId: photo.id, sitePhotoId: photo.sitePhotoId }] : []),
  }
}

export function photoContext(detail: InspectionDetailDto, issueId: string, actionId?: string) {
  const history = detail.issueDetails?.find(entry => entry.issue.id === issueId)?.actions ?? []
  const end = actionId ? history.findIndex(action => action.id === actionId) : history.length
  const last = history.slice(0, Math.max(end, 0)).reverse().find(action => action.kind === 'feedback' || action.kind === 'return')
  return {
    sites: detail.photos.filter(photo => photo.phase === 'site' && !photo.isOperation &&
      (photo.issueId === issueId || (!photo.issueId && photo.inspectionId === detail.inspection.id))),
    feedback: last?.kind === 'feedback' ? last.photos : [],
  }
}
