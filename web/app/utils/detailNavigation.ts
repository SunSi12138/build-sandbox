/** Only list screens and saved records can be a detail page's return destination. */
export function detailReturn(target: string, fallback: string) {
  const path = target.split('?')[0] ?? ''
  return /^\/(?:map|tags|plans|reminders|issues|(?:points|inspections|campaigns)(?:\/(?!new\/?$)[\w-]+)?)\/?$/.test(path)
    ? target
    : fallback
}

/** A visit back to the same place should reuse the original URL instead of nesting returnTo again. */
export function relatedPlace(pointId: string, back: string, currentPath: string) {
  const path = `/points/${pointId}`
  return back.split('?')[0] === path ? back : { path, query: { returnTo: currentPath } }
}
