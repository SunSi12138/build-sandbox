<script setup lang="ts">
import { inspectionDraftConflicts, inspectionPlanId, inspectionItemKey, reusableIssueForm } from '~/utils/inspectionDraft'
import type { CommunityRecord, GeoShape, InspectionScopeValue } from '~/types/community'
import type { InspectionCreateRequest, InspectionDetailDto, InspectionResult, PageDto, PhotoUploadDto, PointDetailDto, PointDto } from '~/types/api'
import { errorMessage, queryText, todayLocal, parseCoordinates } from '~/utils/format'

interface IssueDraft {
  key: number
  itemKey?: string
  description: string
  requirement: string
  deadline: string
  responsibleUnit: string
  photos: PhotoUploadDto[]
}
interface NewPointDraft { name: string; communityId: string; typeId: string; address: string; contact: string; phone: string; coordinates: string; extraValues: Record<string,string|number>; photoIds: string[] }
interface InspectionDraft {
  planId: string
  sharedId: string
  sharedRevision: number
  tempShape: GeoShape | null
  scope: InspectionScopeValue
  submissionKey: string
  pointMode: 'regular' | 'temporary'
  newPoint: NewPointDraft
  pointId: string
  date: string
  inspector: string
  result: InspectionResult
  notes: string
  noticeNumber: string
  photos: PhotoUploadDto[]
  issues: IssueDraft[]
}

definePageMeta({ formPage: true })
useHead({ title: '新增检查 · 社区管理' })
const DRAFT_KEY = 'street-eco.inspection-draft.v2'
const back=computed(()=>{const value=queryText(route.query.returnTo);return /^\/(?:map|points(?:\/[a-zA-Z0-9-]+)?|inspections|plans|reminders)(?:\?|$)/.test(value)?value:'/inspections'})
const route = useRoute()
const router = useRouter()
const toast = useToast()
const { bootstrap, load } = useAppData()
const today = computed(() => bootstrap.value?.today ?? todayLocal())
let nextIssueKey = 1
let draftLoaded = false
let saved = false
let searchTimer: ReturnType<typeof setTimeout> | undefined
let searchRequest: AbortController | undefined
let searchSequence = 0
let leaveDecision: ((leave: boolean) => void) | undefined

function emptyNewPoint(): NewPointDraft { return { name: '', communityId: '', typeId: '', address: '', contact: '', phone: '', coordinates: '', extraValues: {}, photoIds: [] } }
function emptyDraft(pointId = ''): InspectionDraft {
  return { planId: '', sharedId: '', sharedRevision: 0, tempShape: null, scope: { inspectionTypeId: '', useId: '', checklist: [], incompleteReason: '', extraValues:{}, extraPhotoIds:[] }, submissionKey: `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`, pointMode: 'regular', newPoint: emptyNewPoint(), pointId, date: today.value, inspector: bootstrap.value?.settings.defaultInspector ?? '', result: 'normal', notes: '', noticeNumber: '', photos: [], issues: [] }
}
const draft = reactive<InspectionDraft>(emptyDraft())
const initializing = ref(true)
const loadError = ref('')
const saving = ref(false)
const pendingShared = ref<CommunityRecord<InspectionDraft> | null>(null), sharedConflictOpen = ref(false)
const saveError = ref('')
const restored = ref(false)
const storageError = ref('')
const unreadableDraft = ref(false)
const lastSavedAt = ref<number | null>(null)
const selectedPoint = ref<PointDto | null>(null)
const selectedPointDetail = shallowRef<PointDetailDto | null>(null)
const historyBusy = ref(false)
const pointError = ref('')
const pointPickerOpen = ref(true)
const communities = computed(() => (bootstrap.value?.communities ?? []).map(item => ({ label: item.name, value: item.id })))
const pointTypes = computed(() => (bootstrap.value?.pointTypes ?? []).map(item => ({ label: item.name, value: item.id })))
const temporaryFields=computed(()=>bootstrap.value?.pointTypes.find(x=>x.id===draft.newPoint.typeId)?.fields??[])
const temporaryPhotoBusy=ref(false),temporaryPhotoFailed=ref(false)
const selectedCommunity = computed(() => draft.pointMode === 'temporary' ? bootstrap.value?.communities.find(item => item.id === draft.newPoint.communityId)?.name ?? '' : selectedPoint.value?.communityName ?? '')
watch(selectedCommunity, (value, previous) => { for (const issue of draft.issues) if (!issue.responsibleUnit || issue.responsibleUnit === previous) issue.responsibleUnit = value })
const pointSearch = ref('')
const pointOptions = ref<PointDto[]>([])
const pointListError = ref('')
const pointListLoading = ref(false)
const pointPage = ref(1)
const pointTotal = ref(0)
const overallPhotosBusy = ref(false), scopePhotosBusy=ref(false), scopePhotosFailed=ref(false)
const issuePhotosBusy = reactive<Record<number, boolean>>({})
const destructiveOpen = ref(false)
const destructiveAction = ref<'clear' | 'normal' | 'issue'>('clear')
const issueToRemove = ref<number | null>(null)
const conflictOpen = ref(false)
const conflicts = ref<string[]>([])
const entry = computed(() => ({
  pointId: queryText(route.query.pointId),
  useId: queryText(route.query.useId),
  typeId: queryText(route.query.typeId),
  inspector: queryText(route.query.inspector),
  planId: queryText(route.query.planId) || (queryText(route.query.pointId) ? inspectionPlanId(queryText(route.query.returnTo)) : ''),
}))
const scopeInvalid = ref(false)
const leaveOpen = ref(false)

const overallPhotosFailed = ref(false)
const issuePhotosFailed = reactive<Record<string, boolean>>({})
const photosFailed = computed(() => temporaryPhotoFailed.value || scopePhotosFailed.value || overallPhotosFailed.value || draft.issues.some(issue => issuePhotosFailed[issue.key]))
const uploadsBusy = computed(() => temporaryPhotoBusy.value || scopePhotosBusy.value || overallPhotosBusy.value || Object.values(issuePhotosBusy).some(Boolean))
const photoCount = computed(() => draft.photos.length + draft.issues.reduce((count, issue) => count + issue.photos.length, 0))
const formDisabled = computed(() => saving.value || historyBusy.value || initializing.value || conflictOpen.value || sharedConflictOpen.value || !!loadError.value)
// Empty arrays/objects are truthy. Only meaningful business values make a
// draft worth recovering; merely switching to the temporary-place tab does not.
const hasValues = (fields: Record<string, string | number>) =>
  Object.values(fields).some(value => value !== '' && value !== null && value !== undefined)
const hasNewPointContent = computed(() =>
  (['name','communityId','typeId','address','contact','phone','coordinates'] as const)
    .some(field => draft.newPoint[field].trim().length > 0)
  || hasValues(draft.newPoint.extraValues) || draft.newPoint.photoIds.length > 0 || !!draft.tempShape)
const hasScopeContent = computed(() =>
  !!draft.scope.inspectionTypeId || !!draft.scope.useId || !!draft.scope.incompleteReason.trim()
  || hasValues(draft.scope.extraValues) || draft.scope.extraPhotoIds.length > 0
  || draft.scope.checklist.some(item => item.result !== 'unchecked' || !!item.notes.trim()))
const hasDraft = computed(() => Boolean(hasNewPointContent.value || hasScopeContent.value
  || draft.pointId || draft.notes || draft.noticeNumber || draft.photos.length || draft.issues.length
  || draft.result !== 'normal' || draft.inspector !== (bootstrap.value?.settings.defaultInspector ?? '')
  || draft.date !== today.value))
const draftSavedTime = computed(() => {
  if (lastSavedAt.value === null) return ''
  const date = new Date(lastSavedAt.value)
  return `${String(date.getHours()).padStart(2, '0')}:${String(date.getMinutes()).padStart(2, '0')}`
})
const destructiveTitle = computed(() => destructiveAction.value === 'clear' ? '清空这份检查草稿？'
  : destructiveAction.value === 'normal' ? '改为正常检查？' : '移除这条问题？')
const destructiveDescription = computed(() => destructiveAction.value === 'clear'
  ? '草稿中的文字和照片选择将被清空，无法撤销。尚未保存的照片会自动清理。'
  : destructiveAction.value === 'normal' ? `已登记的 ${draft.issues.length} 条问题及其照片选择将被移除，请确认本次检查没有发现问题。`
    : '这条问题的描述、整改要求、期限和照片选择将被移除，无法撤销。')

function readPhotoList(value: unknown): PhotoUploadDto[] {
  if (!Array.isArray(value)) return []
  const seen = new Set<string>()
  return value.filter((photo): photo is PhotoUploadDto => {
    if (!photo || typeof photo !== 'object') return false
    const item = photo as Partial<PhotoUploadDto>
    if (typeof item.id !== 'string' || !/^[0-9a-f]{32}$/.test(item.id) || seen.has(item.id)
      || typeof item.width !== 'number' || !Number.isInteger(item.width) || item.width < 1
      || typeof item.height !== 'number' || !Number.isInteger(item.height) || item.height < 1) return false
    seen.add(item.id)
    return true
  }).slice(0, 100).map(photo => ({ id: photo.id, width: photo.width, height: photo.height }))
}

function loadLocalDraft() {
  try {
    const raw = localStorage.getItem(DRAFT_KEY)
    if (!raw) return
    const envelope: unknown = JSON.parse(raw)
    if (envelope && typeof envelope === 'object' && 'version' in envelope && envelope.version !== 2) { localStorage.removeItem(DRAFT_KEY); return }
    if (!envelope || typeof envelope !== 'object' || !('version' in envelope) || envelope.version !== 2 || !('draft' in envelope)
      || !envelope.draft || typeof envelope.draft !== 'object') throw new Error('草稿格式无法读取。')
    const value = envelope.draft as Record<string, unknown>
    const text = (key: string) => typeof value[key] === 'string' ? value[key] as string : ''
    const issues = Array.isArray(value.issues) ? value.issues : []
    Object.assign(draft, {
      planId: text('planId'), sharedId: text('sharedId'), sharedRevision: typeof value.sharedRevision === 'number' ? value.sharedRevision : 0,
      tempShape: value.tempShape && typeof value.tempShape === 'object' && 'coordinates' in value.tempShape ? value.tempShape : null,
      pointMode: value.pointMode === 'temporary' ? 'temporary' : 'regular',
      newPoint: { ...emptyNewPoint(), ...(value.newPoint && typeof value.newPoint === 'object' ? value.newPoint : {}) },
      pointId: text('pointId'), date: text('date') || today.value, inspector: text('inspector'),
      scope: value.scope && typeof value.scope === 'object' ? {...emptyDraft().scope, ...value.scope} : emptyDraft().scope, submissionKey: text('submissionKey') || emptyDraft().submissionKey,
      result: value.result === 'issues' ? 'issues' : value.result === 'incomplete' ? 'incomplete' : 'normal', notes: text('notes'), noticeNumber: text('noticeNumber'),
      photos: readPhotoList(value.photos),
      issues: issues.filter(issue => issue && typeof issue === 'object').slice(0, 50).map((issue: Record<string, unknown>) => ({
        key: nextIssueKey++, itemKey: typeof issue.itemKey === 'string' ? issue.itemKey : '', description: typeof issue.description === 'string' ? issue.description : '',
        requirement: typeof issue.requirement === 'string' ? issue.requirement : '', deadline: typeof issue.deadline === 'string' ? issue.deadline : '',
        responsibleUnit: typeof issue.responsibleUnit === 'string' ? issue.responsibleUnit : '', photos: readPhotoList(issue.photos),
      })),
    })
    lastSavedAt.value = 'savedAt' in envelope && typeof envelope.savedAt === 'number' ? envelope.savedAt : null
    restored.value = true
  } catch {
    unreadableDraft.value = true
    storageError.value = '草稿无法读取，请清空草稿'
  }
}

function persistDraft() {
  if (!draftLoaded || saved || unreadableDraft.value) return
  try {
    if (!hasDraft.value) { localStorage.removeItem(DRAFT_KEY); lastSavedAt.value = null; return }
    const savedAt = Date.now()
    localStorage.setItem(DRAFT_KEY, JSON.stringify({ version: 2, savedAt, draft }))
    lastSavedAt.value = savedAt
    storageError.value = ''
  } catch {
    storageError.value = '当前浏览器无法保存草稿'
  }
}
watch(draft, persistDraft, { deep: true, flush: 'sync' })

async function fetchPointOptions(reset = true) {
  const requestedPage = reset ? 1 : pointPage.value + 1
  searchRequest?.abort()
  const controller = new AbortController()
  searchRequest = controller
  const sequence = ++searchSequence
  pointListLoading.value = true
  pointListError.value = ''
  try {
    const result = await $fetch<PageDto<PointDto>>('/api/points', {
      query: { temporary: 'false', q: pointSearch.value.trim() || undefined, recent: !pointSearch.value.trim(), page: requestedPage, pageSize: 8 },
      signal: controller.signal,
    })
    if (sequence !== searchSequence) return
    pointOptions.value = reset ? result.items : [...pointOptions.value, ...result.items]
    pointPage.value = result.page
    pointTotal.value = result.total
  } catch (error) {
    if (!controller.signal.aborted && sequence === searchSequence) pointListError.value = errorMessage(error)
  } finally { if (sequence === searchSequence) pointListLoading.value = false }
}

watch(pointSearch, () => {
  if (!draftLoaded) return
  clearTimeout(searchTimer)
  searchTimer = setTimeout(() => { void fetchPointOptions() }, 250)
})

function selectPoint(point: PointDto) {
  const previousCommunity = selectedPoint.value?.communityName
  if (draft.pointId !== point.id) {
    selectedPointDetail.value = null
    draft.scope.useId = ''
    draft.planId = ''
  }
  selectedPoint.value = point
  draft.pointMode = 'regular'
  draft.pointId = point.id
  pointError.value = ''
  pointPickerOpen.value = false
  for (const issue of draft.issues)
    if (!issue.responsibleUnit || issue.responsibleUnit === previousCommunity) issue.responsibleUnit = point.communityName
}

async function fetchSelectedPoint(id: string) {
  if (!id) { selectedPoint.value = null; pointPickerOpen.value = true; return }
  pointError.value = ''
  try {
    const result = await $fetch<PointDetailDto>(`/api/points/${encodeURIComponent(id)}`)
    if (draft.pointId === id) {
      selectPoint(result.point)
      selectedPointDetail.value = result
    }
  } catch (error) {
    if (draft.pointId !== id) return
    pointError.value = errorMessage(error)
    selectedPoint.value = null
    pointPickerOpen.value = true
  }
}

function applyEntry() {
  const { pointId, useId, typeId, inspector, planId } = entry.value
  const fresh = emptyDraft(pointId)
  fresh.scope.useId = useId
  fresh.scope.inspectionTypeId = typeId
  fresh.inspector = inspector || fresh.inspector
  fresh.planId = planId
  Object.assign(draft, fresh)
}

function applyShared(record: CommunityRecord<InspectionDraft>) {
  Object.assign(draft, emptyDraft(), structuredClone(toRaw(record.data)), { sharedId: record.id, sharedRevision: record.revision })
  nextIssueKey = Math.max(0, ...draft.issues.map(x => x.key)) + 1
  restored.value = true
}

async function activateDraft() {
  initializing.value = true
  draftLoaded = true
  try {
    await Promise.all([fetchPointOptions(), draft.pointMode === 'regular' ? fetchSelectedPoint(draft.pointId) : Promise.resolve()])
    persistDraft()
  } finally { initializing.value = false }
}

async function initialize() {
  initializing.value = true
  loadError.value = ''
  try {
    await load()
    if (!draftLoaded) {
      loadLocalDraft()
      const shared = queryText(route.query.draftId)
      if (shared) {
        const record = await $fetch<CommunityRecord<InspectionDraft>>(`/api/records/draft/${encodeURIComponent(shared)}`)
        if (record.archived) throw new Error('这份草稿已提交或移除，请返回草稿箱。')
        // Even with the same revision, local edits may be newer than the server copy.
        if (restored.value) { pendingShared.value = record; sharedConflictOpen.value = true; return }
        applyShared(record)
      } else if (restored.value) {
        conflicts.value = inspectionDraftConflicts(draft, entry.value)
        if (conflicts.value.length) { conflictOpen.value = true; return }
      } else applyEntry()
    }
    await activateDraft()
  } catch (error) { loadError.value = errorMessage(error) }
  finally { initializing.value = false }
}

function backUpCurrentDraft() {
  try {
    const old = localStorage.getItem(DRAFT_KEY)
    if (old) {
      const key = DRAFT_KEY + '.previous'
      if (localStorage.getItem(key) && !window.confirm('草稿箱已有一份上次备份。用当前本机草稿替换该备份吗？取消后可先去草稿箱保存。')) return false
      localStorage.setItem(key, old)
    }
    return true
  } catch { saveError.value = '无法保留本机草稿，请先保存当前草稿再打开其他草稿'; return false }
}

async function acceptShared() {
  if (!pendingShared.value || !backUpCurrentDraft()) return
  applyShared(pendingShared.value)
  sharedConflictOpen.value = false
  pendingShared.value = null
  await activateDraft()
}

async function keepLocal() {
  initializing.value = true
  sharedConflictOpen.value = false
  conflictOpen.value = false
  pendingShared.value = null
  saveError.value = ''
  await router.replace({ query: { returnTo: route.query.returnTo } })
  await activateDraft()
}
async function saveShared() {
  if (saving.value || uploadsBusy.value || photosFailed.value) return
  saving.value = true; saveError.value = ''
  try {
    const name = `${draft.pointMode === 'temporary' ? draft.newPoint.name : selectedPoint.value?.name || '未选场所'} · ${draft.date || '检查草稿'}`
    const record = await $fetch<CommunityRecord<InspectionDraft>>(draft.sharedId ? `/api/records/draft/${draft.sharedId}` : '/api/records/draft', { method: draft.sharedId ? 'PUT' : 'POST', body: { name, parentId: '', revision: draft.sharedRevision, data: draft }, retry: 0 })
    draft.sharedId = record.id; draft.sharedRevision = record.revision; persistDraft()
    toast.add({ title: '已存入草稿箱', color: 'success' })
  } catch (e) { saveError.value = errorMessage(e) } finally { saving.value = false }
}

function dateIsValid(value: string) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return false
  const [year = 0, month = 0, day = 0] = value.split('-').map(Number)
  if (year < 1 || month < 1 || month > 12 || day < 1 || day > 31) return false
  const date = new Date(0)
  date.setFullYear(year, month - 1, day)
  return date.getFullYear() === year && date.getMonth() === month - 1 && date.getDate() === day
}

function defaultDeadline() {
  const [year = 0, month = 0, day = 0] = (dateIsValid(draft.date) ? draft.date : today.value).split('-').map(Number)
  const date = new Date(0)
  date.setHours(12, 0, 0, 0)
  date.setFullYear(year, month - 1, day + 7)
  return `${String(date.getFullYear()).padStart(4, '0')}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`
}

function addIssue() {
  if (draft.issues.length >= 50) {
    toast.add({ title: '每次检查最多登记 50 条问题', color: 'warning' })
    return
  }
  draft.issues.push({ key: nextIssueKey++, description: '', requirement: '', deadline: defaultDeadline(), responsibleUnit: selectedCommunity.value, photos: [] })
  return draft.issues.at(-1)
}

function registerItemIssue(index: number, additional: boolean) {
  const item = draft.scope.checklist[index]
  if (!item || formDisabled.value) return
  const key = inspectionItemKey(draft.scope.inspectionTypeId, index, item.name)
  const issue = reusableIssueForm(draft.issues, key, additional) ?? addIssue()
  if (!issue) return
  if (!issue.itemKey) {
    issue.itemKey = key
    issue.description = [item.name, item.notes.trim()].filter(Boolean).join('：').slice(0, 8000)
  }
  if (draft.result === 'normal') draft.result = 'issues'
  void nextTick(() => {
    const form = document.getElementById(`inspection-issue-${issue.key}`)
    form?.scrollIntoView({ block: 'center', behavior: 'smooth' })
    form?.querySelector('textarea')?.focus({ preventScroll: true })
  })
}

function chooseResult(result: InspectionResult) {
  if (formDisabled.value || uploadsBusy.value || result === draft.result) return
  if (result === 'normal' && draft.scope.checklist.some(item => item.result === 'issues')) {
    toast.add({ title: '请先核对标为“有问题”的检查项', color: 'warning' })
    return
  }
  if (result === 'normal' && draft.issues.length) { destructiveAction.value = 'normal'; destructiveOpen.value = true; return }
  draft.result = result
  if (result === 'issues' && draft.issues.length === 0) addIssue()
}

function clearDraft(pointId = '') {
  unreadableDraft.value = false
  restored.value = false
  storageError.value = ''
  saveError.value = ''
  Object.assign(draft, emptyDraft(pointId))
  selectedPoint.value = null
  selectedPointDetail.value = null
  pointPickerOpen.value = true
  pointError.value = ''
  persistDraft()
}

function confirmDestructiveAction() {
  if (destructiveAction.value === 'clear') clearDraft()
  else if (destructiveAction.value === 'normal') { draft.result = 'normal'; draft.issues = [] }
  else draft.issues = draft.issues.filter(issue => issue.key !== issueToRemove.value)
  destructiveOpen.value = false
}

async function startRequestedPoint() {
  if (!backUpCurrentDraft()) return
  restored.value = false
  saveError.value = ''
  applyEntry()
  conflictOpen.value = false
  await activateDraft()
}

function validate(state: InspectionDraft) {
  const errors: { name: string; message: string }[] = []
  if (state.pointMode === 'temporary') {
    if (!state.newPoint.name.trim()) errors.push({ name: 'newPoint.name', message: '请填写场所名称' })
    if (!state.newPoint.communityId) errors.push({ name: 'newPoint.communityId', message: '请选择所属网格' })
    if (!state.newPoint.typeId) errors.push({ name: 'newPoint.typeId', message: '请选择场所类型' })
    if (!state.newPoint.address.trim()) errors.push({ name: 'newPoint.address', message: '请填写详细地址' })
    const coords = parseCoordinates(state.newPoint.coordinates)
    if (coords.error) errors.push({ name: 'newPoint.coordinates', message: coords.error })
    else if (!state.tempShape && coords.longitude === null) errors.push({ name: 'newPoint.coordinates', message: '请在地图标记位置或填写经纬度' })
  } else if (!state.pointId || !selectedPoint.value) errors.push({ name: 'pointId', message: '请选择一个检查场所。' })
  else if (selectedPoint.value?.disabled) errors.push({ name: 'pointId', message: '该场所已停用，请选择其他场所或先启用。' })
  if (!dateIsValid(state.date)) errors.push({ name: 'date', message: '请选择有效的检查日期。' })
  else if (state.date > today.value) errors.push({ name: 'date', message: '检查日期不能晚于今天。' })
  if (!state.inspector.trim()) errors.push({ name: 'inspector', message: '请填写检查人。' })
  if (scopeInvalid.value) errors.push({ name: 'scope.useId', message: '请确认检查对象后重试' })
  if (!state.scope.inspectionTypeId) errors.push({ name: 'scope.inspectionTypeId', message: '请选择检查类型' })
  if (state.result === 'normal' && state.scope.checklist.some(x => x.result === 'issues')) errors.push({ name: 'result', message: '检查项目中有问题，请选择发现问题并登记详情' })
  if (state.result !== 'incomplete' && state.scope.checklist.some(x => x.result === 'unchecked')) errors.push({ name: 'result', message: '还有项目未检查，请补充结果或选择未完成' })
  if (state.result === 'incomplete' && !state.scope.incompleteReason.trim()) errors.push({ name: 'result', message: '请填写未完成原因' })
  if (state.result !== 'normal') {
    if (state.result === 'issues' && !state.issues.length) errors.push({ name: 'result', message: '发现问题时，请至少登记一条问题。' })
    state.issues.forEach((issue, index) => {
      if (!issue.description.trim()) errors.push({ name: `issues.${index}.description`, message: '请描述现场发现的问题。' })
      if (!dateIsValid(issue.deadline)) errors.push({ name: `issues.${index}.deadline`, message: '请选择有效的整改期限。' })
    })
  }
  return errors
}

function validationFailed() {
  saveError.value = '还有必填内容需要检查，请按提示补充后保存。'
  void nextTick(() => {
    const invalid = document.querySelector<HTMLElement>('[aria-invalid="true"]')
    invalid?.focus()
    invalid?.scrollIntoView({ block: 'center', behavior: 'smooth' })
  })
}

async function saveInspection() {
  if (formDisabled.value) return
  saveError.value = ''
  if (uploadsBusy.value || photosFailed.value) { saveError.value = '还有照片未上传完成或上传失败，请重试、移除失败照片后保存。'; return }
  if (validate(draft).length) { validationFailed(); return }
  saving.value = true
  persistDraft()
  const body: InspectionCreateRequest = {
    ...draft.scope, useId: draft.pointMode === 'regular' ? draft.scope.useId : '', submissionKey: draft.submissionKey, draftId: draft.sharedId || undefined, draftRevision: draft.sharedRevision,
    pointId: draft.pointMode === 'regular' ? draft.pointId : null,
    newPoint: draft.pointMode === 'temporary' ? { shape: draft.tempShape, name: draft.newPoint.name.trim(), communityId: draft.newPoint.communityId, typeId: draft.newPoint.typeId, address: draft.newPoint.address.trim(), contact: draft.newPoint.contact, phone: draft.newPoint.phone, longitude: parseCoordinates(draft.newPoint.coordinates).longitude, latitude: parseCoordinates(draft.newPoint.coordinates).latitude, frequency: 'irregular', disabled: false, temporary: true, extraValues: draft.newPoint.extraValues, photoIds: draft.newPoint.photoIds } : null, date: draft.date, inspector: draft.inspector.trim(), result: draft.result,
    notes: draft.notes, noticeNumber: draft.noticeNumber, photoIds: [...draft.photos.map(photo => photo.id), ...draft.scope.extraPhotoIds],
    issues: draft.result !== 'normal' ? draft.issues.map(issue => ({
      description: issue.description.trim(), requirement: issue.requirement, deadline: issue.deadline,
      responsibleUnit: issue.responsibleUnit, photoIds: issue.photos.map(photo => photo.id),
    })) : [],
  }
  try {
    const result = await $fetch<InspectionDetailDto>('/api/inspections', { method: 'POST', body, retry: 0 })
    saved = true
    try { localStorage.removeItem(DRAFT_KEY) } catch { /* The server record is already durable. */ }
    toast.add({ title: '已保存', color: 'success', duration: 2000 })
    await navigateTo({path:`/inspections/${result.inspection.id}`,query:{returnTo:back.value}})
  } catch (error) { saveError.value = errorMessage(error) }
  finally { saving.value = false }
}

function leavePage(leave: boolean) {
  leaveOpen.value = false
  leaveDecision?.(leave)
  leaveDecision = undefined
}

onBeforeRouteLeave(() => {
  persistDraft()
  if (saved) return true
  if (saving.value) return false
  if (!uploadsBusy.value) return true
  leaveDecision?.(false)
  leaveOpen.value = true
  return new Promise<boolean>(resolve => { leaveDecision = resolve })
})

function beforeUnload(event: BeforeUnloadEvent) {
  persistDraft()
  if (!saved && (uploadsBusy.value || saving.value || historyBusy.value)) { event.preventDefault(); event.returnValue = '' }
}
function onVisibilityChange() { if (document.visibilityState === 'hidden') persistDraft() }

onMounted(() => {
  window.addEventListener('beforeunload', beforeUnload)
  window.addEventListener('pagehide', persistDraft)
  document.addEventListener('visibilitychange', onVisibilityChange)
  void initialize()
})
onBeforeUnmount(() => {
  persistDraft()
  clearTimeout(searchTimer)
  searchRequest?.abort()
  leaveDecision?.(false)
  window.removeEventListener('beforeunload', beforeUnload)
  window.removeEventListener('pagehide', persistDraft)
  document.removeEventListener('visibilitychange', onVisibilityChange)
})
const moreActions = computed(() => [{label:'打开草稿箱',to:'/drafts'}, {label:'清空本机暂存',disabled:!hasDraft.value && !unreadableDraft.value,onSelect:()=>{destructiveAction.value='clear';destructiveOpen.value=true}}])
</script>

<template>
  <div class="page-stack">
    <UModal v-model:open="sharedConflictOpen" title="本机有另一份暂存内容" :dismissible="false" :close="false"><template #body><p>打开所选草稿时，本机暂存内容会留存，可从草稿箱恢复。</p><UAlert v-if="saveError" :description="saveError" color="error" /></template><template #footer><UButton label="继续本机内容" variant="outline" @click="keepLocal" /><UButton label="打开所选草稿" @click="acceptShared" /></template></UModal>
    <PageHeader title="登记检查" :back="back"><template #actions><UButton label="存入草稿箱" variant="outline" :disabled="formDisabled || uploadsBusy || photosFailed" @click="saveShared" /><UDropdownMenu :items="moreActions"><UButton label="更多" color="neutral" variant="ghost" :disabled="saving || uploadsBusy" /></UDropdownMenu></template></PageHeader>
    <PageState :loading="initializing || conflictOpen || sharedConflictOpen" :error="loadError" @retry="initialize">
      <UAlert v-if="storageError" :description="storageError" color="warning" variant="subtle" />
      <UForm id="inspection-form" :state="draft" :validate="validate" class="space-y-3" @submit="saveInspection" @error="validationFailed">
        <div class="form-sections">
          <section class="form-section"><h2>场所</h2><div class="chip-row mb-2"><UButton type="button" color="neutral" variant="ghost" class="filter-chip" :aria-pressed="draft.pointMode === 'regular'" :disabled="formDisabled" @click="draft.pointMode = 'regular'">选择已有场所</UButton><UButton type="button" color="neutral" variant="ghost" class="filter-chip" :aria-pressed="draft.pointMode === 'temporary'" :disabled="formDisabled" data-testid="temporary-point-mode" @click="draft.pointMode = 'temporary'">地图标记临时地点</UButton></div>
            <div v-if="draft.pointMode === 'regular'">
              <UFormField name="pointId" label="检查地点" required>
                <div v-if="selectedPoint && !pointPickerOpen" class="flex items-center gap-2"><p class="min-w-0 flex-1 truncate text-sm">{{ selectedPoint.name }} · {{ selectedPoint.communityName }} · {{ selectedPoint.typeName }}</p><UButton type="button" label="更换" color="neutral" variant="link" :disabled="formDisabled" @click="pointPickerOpen = true" /></div>
                <div v-else><UInput v-model="pointSearch" type="search" icon="i-lucide-search" placeholder="搜索场所" aria-label="搜索已有场所" data-testid="inspection-point-search" class="mb-2 w-full" :disabled="formDisabled" /><p v-if="pointListError" class="text-sm text-error">{{ pointListError }}<UButton type="button" label="重试" color="error" variant="link" @click="fetchPointOptions()" /></p><div v-if="pointListLoading && !pointOptions.length"><USkeleton v-for="row in 3" :key="row" class="my-2 h-12 w-full rounded" /></div><button v-for="point in pointOptions" :key="point.id" type="button" class="flex h-14 w-full items-center border-b border-[var(--divider)] py-2 text-left" :disabled="formDisabled" :aria-pressed="draft.pointId === point.id" data-testid="inspection-point-option" @click="selectPoint(point)"><span class="min-w-0 flex-1"><span class="block truncate text-sm font-medium">{{ point.name }}</span><span class="block truncate text-xs text-muted">{{ point.communityName }} · {{ point.typeName }}</span></span><UIcon v-if="draft.pointId === point.id" name="i-lucide-check" class="size-4 text-primary" /></button><p v-if="!pointListLoading && !pointOptions.length" class="py-3 text-sm text-muted">没有找到场所，可切换到“地图标记临时地点”</p><UButton v-if="pointOptions.length < pointTotal" type="button" label="加载更多" color="neutral" variant="link" :loading="pointListLoading" @click="fetchPointOptions(false)" /></div>
              </UFormField><p v-if="pointError" class="text-sm text-error">{{ pointError }}</p>
            </div>
            <div v-else class="field-grid">
              <UFormField name="newPoint.name" label="名称" required class="field-full"><UInput v-model="draft.newPoint.name" data-testid="temporary-point-name" :maxlength="200" class="w-full"  :disabled="formDisabled" /></UFormField>
              <UFormField name="newPoint.communityId" label="网格" required><USelect v-model="draft.newPoint.communityId" :items="communities" placeholder="请选择" class="w-full"  :disabled="formDisabled" /></UFormField><UFormField name="newPoint.typeId" label="类型" required><USelect v-model="draft.newPoint.typeId" :items="pointTypes" placeholder="请选择" class="w-full"  :disabled="formDisabled" /></UFormField>
              <ExtraFieldValues v-model="draft.newPoint.extraValues" v-model:photo-ids="draft.newPoint.photoIds" :fields="temporaryFields" phase="point" :disabled="formDisabled" @busy="temporaryPhotoBusy=$event" @failed="temporaryPhotoFailed=$event" /><UFormField name="newPoint.address" label="详细地址" required class="field-full"><UInput v-model="draft.newPoint.address" :maxlength="1000" class="w-full"  :disabled="formDisabled" /></UFormField><UFormField name="newPoint.contact" label="联系人"><NameTagsInput v-model="draft.newPoint.contact" :maxlength="100" class="w-full"  :disabled="formDisabled" /></UFormField><UFormField name="newPoint.phone" label="电话"><UInput v-model="draft.newPoint.phone" type="tel" :maxlength="100" class="w-full"  :disabled="formDisabled" /></UFormField><UFormField name="newPoint.coordinates" label="位置" required class="field-full"><LocationPicker v-model="draft.tempShape" :disabled="formDisabled" @picked="shape => { draft.newPoint.coordinates = shape.coordinates[0]!.join(',') }" /><details class="mt-2"><summary class="cursor-pointer text-sm text-muted">填写或导入经纬度</summary><UInput v-model="draft.newPoint.coordinates" aria-label="经纬度" placeholder="经度,纬度" class="w-full mt-2" :disabled="formDisabled" @update:model-value="draft.tempShape = null" /><CoordinateConverter v-model="draft.newPoint.coordinates" :disabled="formDisabled" @converted="shape=>{draft.tempShape=shape}" /></details></UFormField>
            </div>
          </section>
          <InspectionScope v-model="draft.scope" @register-issue="registerItemIssue" @invalid-use="scopeInvalid=$event" :point-id="draft.pointMode === 'regular' ? draft.pointId : ''" :disabled="formDisabled" @busy="scopePhotosBusy=$event" @failed="scopePhotosFailed=$event" />
          <InspectionHistory
            v-if="draft.pointMode === 'regular' && selectedPoint && !scopeInvalid"
            :key="selectedPoint.id" :point-id="selectedPoint.id" :initial="selectedPointDetail"
            :use-id="draft.scope.useId" :type-id="draft.scope.inspectionTypeId" :date="draft.date"
            :disabled="saving || uploadsBusy" @refreshed="selectedPointDetail=$event" @busy="historyBusy=$event"
          />
          <section class="form-section"><h2>检查信息</h2><div class="field-grid"><UFormField name="date" label="检查日期" required><UInput v-model="draft.date" type="date" :max="today" class="w-full" :disabled="formDisabled" data-testid="inspection-date" /></UFormField><UFormField name="inspector" label="检查人" required><NameTagsInput v-model="draft.inspector" :maxlength="100" class="w-full" :disabled="formDisabled" data-testid="inspection-inspector" /></UFormField></div></section>
          <section class="form-section"><h2>检查结果</h2><UFormField name="result"><div class="chip-row"><UButton type="button" color="neutral" variant="ghost" class="filter-chip" :aria-pressed="draft.result === 'normal'" :disabled="formDisabled || uploadsBusy" data-testid="inspection-result-normal" @click="chooseResult('normal')">未发现问题</UButton><UButton type="button" color="neutral" variant="ghost" class="filter-chip" :aria-pressed="draft.result === 'issues'" :disabled="formDisabled || uploadsBusy" data-testid="inspection-result-issues" @click="chooseResult('issues')">发现问题</UButton><UButton type="button" color="neutral" variant="ghost" class="filter-chip" :aria-pressed="draft.result === 'incomplete'" :disabled="formDisabled || uploadsBusy" @click="chooseResult('incomplete')">未完成检查</UButton></div></UFormField>
            <UFormField v-if="draft.result === 'incomplete'" label="未完成原因" required class="mt-3"><UInput v-model="draft.scope.incompleteReason" placeholder="例如：关门、无法进入" class="w-full" /></UFormField>
            <template v-if="draft.result !== 'normal'"><div v-for="(issue, index) in draft.issues" :key="issue.key" :id="`inspection-issue-${issue.key}`" class="problem-form"><div class="mb-2 flex items-center justify-between"><h3 class="text-sm font-semibold">问题 {{ index + 1 }}</h3><UButton type="button" label="移除" color="error" variant="link" :disabled="formDisabled || uploadsBusy" @click="issueToRemove = issue.key; destructiveAction = 'issue'; destructiveOpen = true" /></div><div class="field-grid"><UFormField :name="`issues.${index}.description`" label="问题描述" required class="field-full"><UTextarea v-model="issue.description" data-testid="inspection-issue-description" :rows="3" :maxlength="8000" autoresize class="w-full" :disabled="formDisabled" /></UFormField><UFormField :name="`issues.${index}.requirement`" label="整改要求" class="field-full"><UTextarea v-model="issue.requirement" :rows="2" :maxlength="8000" autoresize class="w-full" :disabled="formDisabled" /></UFormField><UFormField :name="`issues.${index}.deadline`" label="整改期限" class="field-full"><template #label><span class="deadline-label">整改期限<span class="text-error">*</span></span></template><UInput v-model="issue.deadline" type="date" data-testid="inspection-issue-deadline" class="w-full" :disabled="formDisabled" /></UFormField><UFormField :name="`issues.${index}.responsibleUnit`" label="责任单位"><NameTagsInput v-model="issue.responsibleUnit" :maxlength="200" class="w-full" :disabled="formDisabled" /></UFormField><UFormField label="问题照片" class="field-full"><PhotoUploader deferred-removal v-model="issue.photos" phase="site" :quality="bootstrap?.settings.jpegQuality" :disabled="formDisabled" @busy="issuePhotosBusy[issue.key] = $event" @failed="issuePhotosFailed[issue.key] = $event" /></UFormField></div></div><UButton type="button" label="添加问题" icon="i-lucide-plus" variant="outline" class="mt-3" :disabled="formDisabled || draft.issues.length >= 50" @click="addIssue()" /></template>
          </section>
          <section class="form-section"><h2>现场照片</h2><PhotoUploader deferred-removal v-model="draft.photos" phase="site" :quality="bootstrap?.settings.jpegQuality" :disabled="formDisabled" @busy="overallPhotosBusy = $event" @failed="overallPhotosFailed = $event" /></section>
          <section class="form-section"><UFormField name="notes" label="备注"><UTextarea v-model="draft.notes" :rows="3" :maxlength="8000" autoresize class="w-full" :disabled="formDisabled" /></UFormField></section>
        </div>
        <UAlert v-if="saveError" :description="saveError" color="error" variant="subtle" />
        <div class="form-actions"><p class="draft-state" aria-live="polite">{{ photosFailed ? '有照片未完成，请重试或移除' : uploadsBusy ? '照片处理中' : draftSavedTime ? `已在本机暂存 ${draftSavedTime}` : '尚未暂存' }}</p><UButton type="submit" data-testid="inspection-save" label="保存检查记录" :loading="saving" :disabled="formDisabled || uploadsBusy || photosFailed || scopeInvalid || (draft.pointMode === 'regular' && (!selectedPoint || selectedPoint.disabled))" /></div>
      </UForm>
    </PageState>
    <UModal v-model:open="destructiveOpen" :title="destructiveTitle" :description="destructiveDescription"><template #footer><UButton type="button" label="取消" color="neutral" variant="outline" @click="destructiveOpen = false" /><UButton type="button" :label="destructiveAction === 'clear' ? '清空' : destructiveAction === 'normal' ? '改为正常' : '移除'" color="error" @click="confirmDestructiveAction" /></template></UModal>
    <UModal v-model:open="conflictOpen" title="本机有不同的检查草稿" :dismissible="false" :close="false"><template #body><p>本机草稿的{{ conflicts.join('、') }}与本次登记不同。新建后，可在草稿箱恢复上次本机草稿。</p><UAlert v-if="saveError" :description="saveError" color="error" /></template><template #footer><UButton type="button" label="继续草稿" color="neutral" variant="outline" @click="keepLocal" /><UButton type="button" label="备份并新建" @click="startRequestedPoint" /></template></UModal>
    <UModal v-model:open="leaveOpen" title="照片尚未上传完成" description="离开后，未上传的照片需重新选择" :dismissible="false" :close="false"><template #footer><UButton type="button" label="离开" color="neutral" variant="outline" @click="leavePage(true)" /><UButton type="button" label="继续等待" @click="leavePage(false)" /></template></UModal>
  </div>
</template>
