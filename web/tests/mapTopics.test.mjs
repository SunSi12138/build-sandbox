import { test } from 'node:test'
import assert from 'node:assert/strict'
import { mapLegend, mapSymbol } from '../app/utils/mapTopics.ts'

const place = { kind: 'point', disabled: false, color: '#080808', openIssues: 0 }
const purpose = purposeName => ({ purposeName })
test('主题分清未排查、未完成、已排查和整改中的混合状态', () => {
  assert.equal(mapSymbol('inspection', place).label, '未排查')
  assert.equal(mapSymbol('inspection', { ...place, inspectionCount: 1 }).label, '仅有未完成记录')
  assert.equal(mapSymbol('inspection', { ...place, inspectionCount: 2, lastInspectionDate: '2026-01-01' }).label, '已排查')
  const mixed = { ...place, openIssues: 2, awaitingReview: 1, overdueCount: 1 }
  assert.equal(mapSymbol('overdue', mixed).label, '有逾期问题')
  assert.equal(mapSymbol('rectification', mixed).label, '待整改及复核')
  assert.equal(mapSymbol('rectification', { ...mixed, openIssues: 1 }).label, '待复核')
  assert.equal(mapSymbol('rectification', { ...place, issueCount: 2 }).label, '已办结')
})
test('用途图例按当前要素去重，保留多用途并忽略停用场所', () => {
  const shop = { ...place, uses: [purpose('商店'), purpose('商店')] }
  const mixed = { ...place, uses: [purpose('商店'), purpose('住宅')] }
  const symbols = mapLegend('purpose', [shop, mixed, shop, { ...place, disabled: true }])
  assert.equal(symbols.length, 2)
  assert.deepEqual(symbols.find(s => s.label === '商店'), mapSymbol('purpose', shop))
  assert.match(mapSymbol('purpose', shop).color, /^#[0-9a-f]{6}$/)
  assert.equal(mapSymbol('purpose', mixed).label, '多种用途')
  assert.equal(mapSymbol('base', mixed).color, place.color)
})
