// Run against a disposable, empty CommunityGIS database and a generated web build.
// From web/: npx playwright install --with-deps chromium && node community-smoke.mjs
import assert from 'node:assert/strict'
import fs from 'node:fs/promises'
import path from 'node:path'
import { chromium } from 'playwright'
import qrcode from 'qrcode-generator'

const base = new URL(process.env.BASE_URL || process.env.COMMUNITY_TEST_URL || 'http://127.0.0.1:5199')
const output = path.resolve(process.env.COMMUNITY_TEST_OUTPUT || '../work/checks')
await fs.mkdir(output, { recursive: true })

async function request(url, options) {
  const response = await fetch(new URL(url, base), { signal: AbortSignal.timeout(30000), ...options })
  if (!response.ok) throw new Error(`${url} returned ${response.status} ${await response.text()}`)
  return response
}
async function api(url, body, method = 'POST') {
  const response = await request(url, body === undefined ? {} : {
    method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  })
  return response.status === 204 ? undefined : response.json()
}
async function officeFile(url, filename) {
  const bytes = Buffer.from(await (await request(url)).arrayBuffer())
  assert.equal(bytes.readUInt32LE(0), 0x04034b50, filename)
  assert.ok(bytes.includes(Buffer.from(filename.endsWith('.docx') ? 'word/document.xml' : 'xl/workbook.xml')), filename)
  await fs.writeFile(path.join(output, filename), bytes)
}

console.log('Creating a place with an active business, polygon and tags')
const boot = await api('/api/bootstrap')
assert.equal((await api('/api/points?pageSize=1')).total, 0, 'Use an empty test database')
const grid = await api('/api/communities', { name: '功能检查网格', title: '功能检查网格' })
const type = await api('/api/point-types', {
  name: '沿街门面', fields: [{ id: 'features', type: 'tags', label: '经营特点', required: true }],
})
const purpose = (await api('/api/records/purpose-type')).find(item => item.name === '商店')
assert.ok(purpose, 'Missing default shop purpose')
const place = await api('/api/place-dossiers', {
  point: {
    name: '幸福路18号', communityId: grid.id, typeId: type.id, address: '幸福路18号',
    frequency: 'monthly', extraValues: { features: '临街，零售 临街' },
    shape: { type: 'Polygon', coordinates: [[88.892, 29.274], [88.894, 29.274], [88.894, 29.276], [88.892, 29.276], [88.892, 29.274]] },
  },
  uses: [{
    parentId: '', name: '便民商店',
    data: {
      position: '一楼', purposeId: purpose.id, contact: '张某', phone: '', startDate: boot.today,
      state: '使用中', endDate: '', notes: '', photoIds: [], values: { business: '日用品' },
    },
  }],
})
assert.equal(place.extraValues.features, '临街 零售')
const [use] = await api(`/api/records/use?parentId=${place.id}`)
assert.equal(use.data.purposeId, purpose.id)
const feature = (await api('/api/map')).features.find(item => item.kind === 'point' && item.id === place.id)
assert.equal(feature.shape.type, 'Polygon')
assert.equal(feature.uses[0].id, use.id)
const converted = await api('/api/map/coordinates?lon=88.893426&lat=29.274331&system=gcj02')
assert.equal(converted.type, 'Point')
assert.notEqual(converted.coordinates[0][0], 88.893426)
const tag = await api('/api/tags', { name: '重点跟进' })
await api(`/api/tags/point/${place.id}`, { tagIds: [tag.id], revision: 0 }, 'PUT')
const tagged = await api(`/api/tags/${tag.id}/records`)
assert.ok(tagged.some(row => row.kind === 'point' && row.id === place.id && row.name === place.name))

console.log('Creating historical inspections and checking submission idempotency')
const inspectionType = await api('/api/records/inspection-type', {
  name: '现场巡查', parentId: '', data: { items: ['通道畅通'], fields: [] },
})
const duplicates = await api('/api/points/nearby', { name: place.name, address: place.address })
assert.equal(duplicates.items[0].id, place.id)
const plan = await api('/api/records/plan', {
  name: '沿街商户检查', parentId: '',
  data: { inspector: '王某', from: boot.today, to: boot.today, typeId: inspectionType.id, pointIds: [place.id], notes: '' },
})
assert.equal((await api('/api/plans/progress')).length, 0)
const common = { pointId: place.id, date: boot.today, inspector: '王某', inspectionTypeId: inspectionType.id }
const input = {
  ...common, result: 'issues', useId: use.id, submissionKey: 'smoke-inspection',
  checklist: [{ name: '通道畅通', result: 'issues', notes: '有堆物' }],
  issues: [{ description: '通道堆物', requirement: '清理通道', deadline: boot.today, responsibleUnit: '店主' }],
}
const inspection = await api('/api/inspections', input)
const id = inspection.inspection.id
assert.equal((await api('/api/inspections', input)).inspection.id, id)
const incomplete = await api('/api/inspections', {
  ...common, result: 'incomplete', incompleteReason: '二楼关门', submissionKey: 'smoke-incomplete',
  checklist: [{ name: '通道畅通', result: 'unchecked', notes: '' }],
})
assert.equal(incomplete.inspection.rectifyStatus, 'incomplete')

const progress = await api('/api/plans/progress')
assert.deepEqual(progress, [{ planId: plan.id, pointId: place.id, lastDate: boot.today }])

const browser = await chromium.launch({ headless: true })
const context = await browser.newContext({
  viewport: { width: 1440, height: 1000 }, acceptDownloads: true,
  timezoneId: process.env.TZ || Intl.DateTimeFormat().resolvedOptions().timeZone,
})
const external = [], errors = []
await context.route('**/*', route => {
  const url = new URL(route.request().url())
  if (url.origin !== base.origin && ['http:', 'https:'].includes(url.protocol)) {
    external.push(url.href)
    return route.abort()
  }
  return route.continue()
})
const page = await context.newPage()
page.setDefaultTimeout(20000)
page.on('pageerror', error => errors.push(error.message))
page.on('response', response => {
  if (response.status() >= 400 && new URL(response.url()).pathname.startsWith('/api/')) {
    console.warn(`${response.status()} ${response.url()}`)
  }
})
const navigate = route => page.goto(new URL('/#' + route, base).href)
const screenshot = filename => page.screenshot({ path: path.join(output, filename), fullPage: true })
const button = name => page.getByRole('button', { name, exact: true })
async function submit(url, trigger) {
  const [response] = await Promise.all([
    page.waitForResponse(res => new URL(res.url()).pathname === url && res.request().method() === 'POST'),
    trigger.click(),
  ])
  if (!response.ok()) throw new Error(`${url} returned ${response.status()} ${await response.text()}`)
  return response.json()
}
async function mobileScreenshot(filename) {
  await screenshot(filename)
  const excess = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
  assert.ok(excess <= 1, `${filename} overflows viewport by ${excess}px`)
}
async function batch(label, mode, notes) {
  await button(label).click()
  await page.locator('#batch-form textarea').first().fill(notes)
  const result = await submit(`/api/inspections/${id}/${mode}`, page.getByTestId('batch-save'))
  await page.locator('#batch-form').waitFor({ state: 'hidden' })
  assert.equal(result.issues[0].status, mode === 'feedback' ? 'feedback' : 'closed')
}

try {
  console.log('Checking offline QR codes on both address menus')
  const trigger = page.getByTestId('listen-trigger')
  const qrButtons = page.getByTestId('listen-qr-button')
  await navigate('/')
  await trigger.click()
  await button('开启手机访问').waitFor()
  assert.equal(await qrButtons.count(), 0, 'Loopback-only mode must not display a QR code')
  await page.keyboard.press('Escape')
  await button('开启手机访问').waitFor({ state: 'hidden' })

  // Supply two test adapters without binding a public interface on the runner.
  const systemInfo = await api('/api/system')
  const primary = 'http://192.168.2.3:5927', secondary = 'http://10.1.1.2:5927'
  const fixtures = { ...systemInfo, port: 5927, localUrl: 'http://localhost:5927', listen: ['0.0.0.0'],
    addresses: ['http://localhost:5927', 'http://127.0.0.1:5927', 'http://0.0.0.0:5927', primary, secondary],
    interfaces: [{ name: 'Wi-Fi', address: '192.168.2.3', other: false }, { name: 'LAN', address: '10.1.1.2', other: false }] }
  await page.route('**/api/system', route => route.fulfill({ json: fixtures }))
  for (const [screenPath, address] of [['/', primary], ['/settings?tab=access', secondary]]) {
    await navigate(screenPath)
    await trigger.click()
    await button('关闭手机访问').waitFor()
    assert.equal(await qrButtons.count(), 2)
    if (address === secondary) await page.getByText('打不开？查看其他地址', { exact: true }).click()
    await button(`显示 ${address} 的二维码`).click()
    const dialog = page.getByTestId('listen-qr-dialog')
    await dialog.waitFor()
    assert.equal(await dialog.locator('a').textContent(), address)
    const code = qrcode(0, 'M')
    code.addData(address)
    code.make()
    const size = code.getModuleCount()
    const svg = dialog.getByRole('img', { name: '扫码打开 ' + address, exact: true })
    assert.equal(await svg.getAttribute('viewBox'), `0 0 ${size + 8} ${size + 8}`)
    const actual = await svg.locator('rect[fill="black"]').evaluateAll(rects =>
      rects.map(rect => [Number(rect.getAttribute('x')), Number(rect.getAttribute('y'))]))
    const expected = []
    for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) if (code.isDark(y, x)) expected.push([x + 4, y + 4])
    assert.deepEqual(actual, expected)
    if (address === primary) await dialog.screenshot({ path: path.join(output, 'lan-qr.png') })
    await page.keyboard.press('Escape')
    await dialog.waitFor({ state: 'hidden' })
  }
  await page.unroute('**/api/system')
  console.log('Checking the desktop map and place details')
  await page.locator('.sidebar-nav-link[href*="/map"]').click()
  await page.waitForURL('**/#/map')
  await page.getByTestId('map-workspace').waitFor()
  await page.getByTestId('map-workspace').locator('canvas').first().waitFor({ state: 'attached' })
  await screenshot('map-desktop.png')
  await navigate(`/points/${place.id}`)
  await page.getByRole('heading', { name: place.name, exact: true }).waitFor()
  await page.locator('.use-row strong').filter({ hasText: use.name }).first().waitFor()
  await page.getByTestId('tags-point').getByText('重点跟进', { exact: true }).waitFor()
  const files = '/api/points/' + place.id + '/attachments'
  const uploaded = page.waitForResponse(r => new URL(r.url()).pathname === files && r.request().method() === 'POST')
  await page.locator('section').filter({ has: page.getByRole('heading', { name: '档案附件', exact: true }) })
    .locator('input[type=file][accept*=".pdf"]').first().setInputFiles({ name: '资料.txt', mimeType: 'text/plain', buffer: Buffer.from('社区档案') })
  const response = await uploaded
  assert.equal(response.status(), 201, 'attachment upload')
  const file = await response.json()
  assert.equal(await (await request(files + '/' + file.id)).text(), '社区档案')
  await page.getByText('资料.txt', { exact: false }).first().waitFor()
  await screenshot('place-desktop.png')
  await page.getByTestId('tags-point').getByText('重点跟进', { exact: true }).click()
  await page.getByRole('link').filter({ hasText: place.name }).first().waitFor()
  await navigate('/settings?tab=access')
  await page.getByTestId('listen-trigger').waitFor()
  await page.locator('.sidebar-nav-link[href*="/map"]').click()
  await page.getByTestId('map-workspace').waitFor()
  await page.locator('.sidebar-nav-link[href*="/settings"]').click()
  await page.getByTestId('listen-trigger').waitFor()
  assert.match(page.url(), /tab=access/)

  console.log('Recording feedback and review in a mobile inspection')
  await page.setViewportSize({ width: 390, height: 844 })
  const params = new URLSearchParams({ pointId: place.id, typeId: inspectionType.id, useId: use.id, inspector: common.inspector })
  await navigate('/inspections/new?' + params)
  const history = page.getByTestId('inspection-history')
  await history.getByText('通道堆物', { exact: true }).waitFor()
  await mobileScreenshot('inspection-mobile.png')
  await batch('记录整改反馈', 'feedback', '已清理')
  await batch('复核通过', 'review', '现场确认已清理')
  await history.getByText('历史未结问题 · 0 条', { exact: true }).waitFor()

  console.log('Checking multiple problems, photo upload and draft isolation')
  await page.locator('.check-item [role="combobox"]').first().click()
  await page.getByRole('option', { name: '有问题', exact: true }).click()
  await page.locator('.problem-form').first().waitFor()
  await button('本项再登记一条问题').click()
  await page.locator('.problem-form').nth(1).waitFor()
  const site = page.locator('section.form-section').filter({ has: page.getByRole('heading', { name: '现场照片', exact: true }) })
  await site.getByTestId('photo-file-input').setInputFiles(path.join(output, 'map-desktop.png'))
  await site.getByTestId('photo-uploaded').waitFor({ timeout: 30000 })
  const draft = await submit('/api/records/draft', button('存入草稿箱'))
  assert.equal(draft.data.photos.length, 1)
  assert.equal(draft.data.issues.length, 2)
  assert.equal(draft.data.result, 'issues')
  assert.equal(draft.data.scope.useId, use.id)
  await navigate('/drafts')
  await page.getByRole('heading', { name: '草稿箱', exact: true }).waitFor()
  await navigate('/inspections/new?pointId=' + place.id)
  await button('继续草稿').click()
  await site.getByTestId('photo-uploaded').waitFor()
  await page.locator('.problem-form').nth(1).waitFor()
  const local = await page.evaluate(() => JSON.parse(localStorage.getItem('street-eco.inspection-draft.v2')).draft)
  assert.equal(local.scope.useId, use.id)
  assert.equal(local.photos[0].id, draft.data.photos[0].id)

  console.log('Checking retained business history, statistics and exports')
  await api(`/api/records/use/${use.id}`, {
    name: use.name, parentId: place.id, data: { ...use.data, state: '已结束', endDate: boot.today }, revision: use.revision,
  }, 'PUT')
  const saved = await api(`/api/inspections/${id}`)
  assert.equal(saved.inspection.useName, use.name)
  assert.equal(saved.issues[0].status, 'closed')
  assert.equal(saved.issues[0].reviewConclusion, '现场确认已清理')
  const { total } = await api(`/api/statistics?communityId=${grid.id}&from=${boot.today}&to=${boot.today}`)
  assert.deepEqual([total.inspections, total.incomplete, total.closed, total.checkedPlaces], [2, 1, 1, 1])
  const selected = await api(`/api/reports/inspections?ids=${incomplete.inspection.id}`)
  assert.deepEqual(selected.rows.map(row => row[0]), [incomplete.inspection.id])
  for (const format of ['xlsx', 'docx']) {
    await officeFile(`/api/reports/inspections/${format}`, `检查台账.${format}`)
    await officeFile(`/api/reports/work/${format}`, `综合工作报告.${format}`)
    await officeFile(`/api/reports/statistics/${format}`, `工作统计.${format}`)
  }
  await officeFile(`/api/points/${place.id}/export/record`, '场所档案.docx')
  await officeFile(`/api/inspections/${id}/export/record`, '检查记录.docx')
  await navigate('/statistics')
  await page.getByRole('heading', { name: '工作统计', exact: true }).waitFor()
  await page.getByText('按网格', { exact: true }).first().waitFor()
  const summary = page.locator('.mobile-summary summary').first()
  await summary.click()
  await page.locator('.mobile-summary dd').first().waitFor()
  await mobileScreenshot('statistics-mobile.png')
  await navigate('/reports?kind=inspections')
  await page.getByRole('heading', { name: '统计导出', exact: true }).waitFor()
  await page.getByLabel('选择第 1 条', { exact: true }).check()
  const [download] = await Promise.all([
    page.waitForEvent('download'), button('导出所选 1 条 Excel').click(),
  ])
  await download.saveAs(path.join(output, '勾选导出.xlsx'))
  assert.ok((await fs.readFile(path.join(output, '勾选导出.xlsx'))).includes(Buffer.from('xl/workbook.xml')))
  const other = await api('/api/communities', { name: '相邻网格', title: '相邻网格' })
  const current = (await api('/api/map')).features.find(row => row.kind === 'point' && row.id === place.id)
  await api('/api/points/batch-grid', { communityId: other.id, items: [{ id: place.id, revision: current.pointRevision }] })
  assert.equal((await api('/api/points/' + place.id)).point.communityId, other.id)
  assert.equal((await api('/api/inspections/' + id)).inspection.communityId, grid.id, 'Keep the historical inspection grid')
  assert.deepEqual(errors, [], 'Browser page errors')
  assert.deepEqual(external, [], 'The browser attempted to reach external services')
  const result = { api: 'passed', word: true, excel: true, compressedPhoto: true, sharedDraft: true, statistics: true,
    selectedExport: true, offlineAddressQr: true, tags: true, mobile: true, externalRequests: external, pageErrors: errors, placeId: place.id, inspectionId: id }
  await fs.writeFile(path.join(output, 'result.json'), JSON.stringify(result, null, 2))
  console.log(JSON.stringify(result))
} catch (error) {
  console.error('Failure at', page.url(), { errors, external })
  await screenshot('failure.png').catch(() => {})
  await fs.writeFile(path.join(output, 'failure.txt'), await page.locator('body').innerText().catch(() => ''))
  throw error
} finally {
  await browser.close()
}
