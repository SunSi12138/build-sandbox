<script setup lang="ts">
const tabLocations = useState<Record<string,string>>('tabLocations', () => ({}))
import { errorMessage, todayLocal as today } from '~/utils/format'
import { downloadWord } from '~/utils/wordDownload'

interface Row {
  id:string; name:string; places:number; checkedPlaces:number; coverage:string
  temporaryPlaces:number; checkedTemporary:number; disabledPlaces:number; checkedDisabled:number
  inspections:number; incomplete:number; issues:number; pending:number; awaiting:number
  closed:number; overdue:number; returned:number; repeated:number
}
interface Section { title:string; headers:string[]; rows:string[][] }
interface WorkReport { title:string; scope:string; sections:Section[] }
const work = ref<WorkReport|null>(null)
interface Summary { from:string; to:string; total:Row; grids:Row[]; types:Row[] }
const { bootstrap, load } = useAppData()
const route = useRoute(), router = useRouter()
const from = ref(String(route.query.from || today().slice(0,8)+'01'))
const to = ref(String(route.query.to || today()))
const communityId = ref(String(route.query.communityId || ''))
const busy = ref(false), error = ref(''), data = ref<Summary|null>(null)
const grids = computed(() => [{label:'全部网格',value:'all'},...(bootstrap.value?.communities??[]).map(x=>({label:x.name,value:x.id}))])
const filters = computed(() => ({from:from.value,to:to.value,communityId:communityId.value}))
const signature = computed(() => JSON.stringify(filters.value)), queried = ref('')
const changed = computed(() => signature.value !== queried.value)
const communityIdOption = useAllOption(communityId)
const gridRows = computed(() => data.value ? [data.value.total,...data.value.grids] : [])
const outcomeColumns = [
  ['inspections','检查次数'], ['incomplete','未完成检查'], ['checkedPlaces','已查常态'],
  ['checkedTemporary','已查临时'], ['checkedDisabled','已查停用'], ['issues','问题数'],
  ['pending','待整改'], ['awaiting','待复查'], ['closed','已完成整改'],
  ['overdue','超期'], ['returned','曾退回'], ['repeated','重复整改']
] as const
function coverageCells(row: Row) {
  return [
    ['已查 / 在用常态', row.checkedPlaces, row.places],
    ['已查 / 在用临时', row.checkedTemporary, row.temporaryPlaces],
    ['已查 / 已停用', row.checkedDisabled, row.disabledPlaces]
  ] as const
}
let sequence = 0

async function query() {
  work.value = null
  const request = ++sequence, key = signature.value, params = {...filters.value}
  error.value = ''
  if (!params.from || !params.to || params.from > params.to) {
    error.value = !params.from || !params.to ? '请填写开始和结束日期' : '开始日期不能晚于结束日期'
    busy.value = false
    return
  }
  busy.value = true
  try {
    const result = await $fetch<Summary>('/api/statistics',{query:params})
    if (request === sequence) {
      data.value = result
      queried.value = key
      await router.replace({query:params})
    }
  } catch(e) {
    if (request === sequence) { queried.value=''; error.value=errorMessage(e) }
  } finally { if (request === sequence) busy.value=false }
}

async function previewWork() {
  if (busy.value || changed.value || !data.value) return
  const request = ++sequence
  busy.value = true
  error.value = ''
  try {
    const result = await $fetch<WorkReport>('/api/reports/work', {query:filters.value})
    if (request === sequence) work.value = result
  } catch(e) {
    if (request === sequence) error.value=errorMessage(e)
  } finally { if (request === sequence) busy.value=false }
}

async function download(format:string, kind='statistics') {
  if (busy.value || changed.value || !data.value) return
  busy.value = true
  error.value = ''
  try {
    const title = kind === 'work' ? '综合工作报告' : '工作统计'
    await downloadWord(`/api/reports/${kind}/${format}?${new URLSearchParams(filters.value)}`,`${title}.${format}`)
  } catch(e) { error.value=errorMessage(e) } finally { busy.value=false }
}

onMounted(async () => { try { await load(); await query() } catch(e) { error.value=errorMessage(e) } })
onBeforeUnmount(() => { sequence++ })
</script>

<template>
  <div class="page-stack">
    <PageHeader title="工作统计" :back="tabLocations['/reports'] ?? '/reports'" />
    <section class="panel panel-body space-y-3">
      <div class="field-grid">
        <UFormField label="开始日期"><UInput v-model="from" type="date" class="w-full" /></UFormField>
        <UFormField label="结束日期"><UInput v-model="to" type="date" class="w-full" /></UFormField>
        <UFormField label="网格（含下级）"><USelect v-model="communityIdOption" :items="grids" class="w-full" /></UFormField>
      </div>
      <div class="flex gap-2 flex-wrap">
        <UButton label="查询" :loading="busy" @click="query" />
        <UButton label="综合工作报告" :disabled="changed||busy" @click="previewWork" />
        <UButton label="导出 Excel" variant="outline" :disabled="changed||busy" @click="download('xlsx')" />
        <UButton label="导出 Word" variant="outline" :disabled="changed||busy" @click="download('docx')" />
      </div>
    </section>
    <UAlert v-if="error" :description="error" color="error" />
    <template v-if="data">
      <UAlert v-if="changed" description="条件已改变，下方仍显示上次查询结果。请重新查询。" color="warning" />
      <section v-if="work" class="panel">
        <div class="panel-head flex-wrap gap-2">
          <strong>{{work.title}}</strong>
          <div class="flex flex-wrap gap-2">
            <UButton label="下载报告 Word" :disabled="changed||busy" @click="download('docx','work')" />
            <UButton label="下载报告 Excel" variant="outline" :disabled="changed||busy" @click="download('xlsx','work')" />
            <UButton label="收起" variant="ghost" color="neutral" @click="work=null" />
          </div>
        </div>
        <div class="panel-body space-y-4">
          <p class="text-sm text-muted">{{work.scope}}</p>
          <section v-for="section in work.sections" :key="section.title">
            <h3 class="font-semibold">{{section.title}}</h3>
            <div v-if="section.rows.length" class="overflow-auto">
              <table class="w-full text-sm work-table">
                <thead><tr><th v-for="header in section.headers" :key="header">{{header}}</th></tr></thead>
                <tbody><tr v-for="(row,i) in section.rows" :key="i">
                  <td v-for="(cell,j) in row" :key="j">{{cell}}</td>
                </tr></tbody>
              </table>
            </div>
            <p v-else class="text-sm text-muted">当前筛选条件下没有记录。</p>
          </section>
        </div>
      </section>
      <div class="stats-grid">
        <div v-for="card in [
          {label:'常态覆盖率',value:data.total.coverage},{label:'检查次数',value:data.total.inspections},
          {label:'发现问题',value:data.total.issues},{label:'已完成整改',value:data.total.closed},
          {label:'待整改',value:data.total.pending},{label:'待复查',value:data.total.awaiting},
          {label:'尚未完成且超期',value:data.total.overdue},{label:'重复整改',value:data.total.repeated}
        ]" :key="card.label" class="stat-block"><span>{{card.label}}</span><strong class="stat-number">{{card.value}}</strong></div>
      </div>
      <section class="panel">
        <div class="panel-head"><strong>场所覆盖</strong></div>
        <p class="panel-body text-sm text-muted">
          各网格只列直属场所，合计包含下级。覆盖率按在用常态场所计算，同一场所仅计一次。未完成和调入当前网格之前的检查不计入已查数。没有在用常态场所时显示“—”。
        </p>
        <div class="mobile-summary">
          <details v-for="row in gridRows" :key="row.id">
            <summary><strong>{{ row.name }}</strong><span>常态覆盖率 {{ row.coverage }}</span></summary>
            <dl>
              <div v-for="[label,checked,total] in coverageCells(row)" :key="label">
                <dt>{{ label }}</dt><dd>{{ checked }} / {{ total }}</dd>
              </div>
            </dl>
          </details>
        </div>
        <div class="wide-summary overflow-auto">
          <table class="w-full text-sm">
            <thead><tr><th>网格</th><th>常态覆盖率</th><th>已查 / 在用常态</th><th>已查 / 在用临时</th><th>已查 / 已停用</th></tr></thead>
            <tbody><tr v-for="row in gridRows" :key="row.id">
              <td>{{row.name}}</td><td>{{row.coverage}}</td><td>{{row.checkedPlaces}} / {{row.places}}</td>
              <td>{{row.checkedTemporary}} / {{row.temporaryPlaces}}</td><td>{{row.checkedDisabled}} / {{row.disabledPlaces}}</td>
            </tr></tbody>
          </table>
        </div>
      </section>
      <p class="text-sm text-muted">
        按检查日期和当时所属网格统计。整改为这些检查发现问题的当前状态。曾退回和重复整改均按问题去重，重复整改指同一问题至少两次反馈。
      </p>
      <section v-for="group in [{name:'按网格',rows:gridRows},{name:'按检查类型',rows:data.types}]" :key="group.name" class="panel">
        <div class="panel-head"><strong>{{group.name}}</strong></div>
        <template v-if="group.rows.length">
          <div class="mobile-summary">
            <details v-for="row in group.rows" :key="row.id">
              <summary>
                <strong>{{ row.name }}</strong>
                <span>检查 {{ row.inspections }} 次 · 问题 {{ row.issues }} 项</span>
              </summary>
              <dl>
                <div v-for="[key,label] in outcomeColumns" :key="key"><dt>{{ label }}</dt><dd>{{ row[key] }}</dd></div>
              </dl>
            </details>
          </div>
          <div class="wide-summary overflow-auto">
            <table class="w-full text-sm">
              <thead><tr><th>名称</th><th v-for="[key,label] in outcomeColumns" :key="key">{{ label }}</th></tr></thead>
              <tbody><tr v-for="row in group.rows" :key="row.id">
                <td>{{row.name}}</td><td v-for="[key] in outcomeColumns" :key="key">{{ row[key] }}</td>
              </tr></tbody>
            </table>
          </div>
        </template>
        <EmptyState v-else title="没有符合条件的检查记录" />
      </section>
    </template>
  </div>
</template>
<style scoped>
th,td{padding:12px;text-align:left;white-space:nowrap;border-bottom:1px solid var(--border)}
th:first-child,td:first-child{position:sticky;left:0;background:var(--ui-bg,white)}
.work-table td{white-space:normal;overflow-wrap:anywhere;min-width:5em;max-width:40em}
.mobile-summary { display: none }
@media (max-width: 720px) {
  .wide-summary { display: none }
  .mobile-summary { display: block; font-size: 14px }
  details { padding: 0 12px; border-top: 1px solid var(--border) }
  summary { cursor: pointer; padding-block: 14px; overflow-wrap: anywhere }
  summary span { float: right; margin-left: 8px; color: var(--ui-text-muted) }
  summary::after { content: ""; display: block; clear: both }
  dl { display: grid; grid-template-columns: repeat(2,minmax(0,1fr)); gap: 10px 16px; padding-bottom: 14px }
  dl div { display: flex; justify-content: space-between; gap: 4px; flex-wrap: wrap }
  dt { color: var(--ui-text-muted) }
  dd { font-weight: 600; font-variant-numeric: tabular-nums }
}
</style>
