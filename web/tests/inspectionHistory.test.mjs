import assert from 'node:assert/strict'
import test from 'node:test'
import { inspectionHistory } from '../app/utils/inspectionHistory.ts'

const base = { pointId: 'p', useId: 'a', inspectionTypeId: 't', date: '2026-04-08', useName: '同名商户' }
const detail = {
  point: { id: 'p' },
  inspections: [
    { ...base, id: 'voided', voided: true },
    { ...base, id: 'b-1', useId: 'b' },
    { ...base, id: 'a-2', inspectionTypeId: 'u' },
    { ...base, id: 'a-1', date: '2026-03-18', result: 'incomplete' },
  ],
  openIssues: [
    { pointId: 'p', inspectionId: 'a-1', status: 'feedback' },
    { pointId: 'p', inspectionId: 'a-2', status: 'pending' },
    { pointId: 'p', inspectionId: 'b-1', status: 'pending' },
    { pointId: 'p', inspectionId: 'voided', status: 'pending' },
    { pointId: 'p', inspectionId: 'a-1', status: 'pending', voided: true },
    { pointId: 'p', inspectionId: 'a-2', status: 'closed' },
    { pointId: 'p', inspectionId: 'missing', status: 'pending' },
  ],
}

test('history uses exact business IDs and the selected checklist, pending work spans types', () => {
  const history = inspectionHistory(detail, 'a', 't', '2026-04-08')
  assert.equal(history.previous.id, 'a-1')
  assert.equal(history.previous.result, 'incomplete')
  assert.deepEqual(history.open.map(row => row.inspection.id), ['a-1', 'a-2'])
})
test('whole-place inspections show pending work for all businesses but exclude closed or voided records', () => {
  const history = inspectionHistory(detail, '', '', '')
  assert.equal(history.previous.id, 'b-1')
  assert.deepEqual(history.open.map(row => row.inspection.id), ['a-1', 'a-2', 'b-1'])
})
test('backdated registrations do not treat future checks as a previous conclusion', () => {
  assert.equal(inspectionHistory(detail, 'a', '', '2026-04-01').previous.id, 'a-1')
  assert.equal(inspectionHistory(detail, 'a', '', '2026-02-01').previous, undefined)
})
