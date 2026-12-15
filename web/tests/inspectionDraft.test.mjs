import assert from 'node:assert/strict'
import test from 'node:test'
import { inspectionDraftConflicts, inspectionPlanId, inspectionItemKey, reusableIssueForm } from '../app/utils/inspectionDraft.ts'

const draft = { pointId: 'p', pointMode: 'regular', scope: { useId: 'a', inspectionTypeId: 't' }, planId: 'plan1' }
const entry = { pointId: 'p', useId: 'a', typeId: 't', planId: 'plan1' }
test('opening a bare draft link or the same assignment preserves the draft', () => {
  assert.deepEqual(inspectionDraftConflicts(draft, { pointId: '', useId: '', typeId: '', planId: '' }), [])
  assert.deepEqual(inspectionDraftConflicts(draft, entry), [])
})
test('another shop, whole place or temporary location prompts for a decision', () => {
  for (const useId of ['b', '']) assert.deepEqual(inspectionDraftConflicts(draft, { ...entry, useId }), ['检查对象'])
  assert.deepEqual(inspectionDraftConflicts({ ...draft, pointMode: 'temporary' }, entry), ['场所'])
  assert.equal(draft.scope.useId, 'a')
})
test('the same place can appear under multiple types and plans', () => {
  const planId = inspectionPlanId('/plans?filter=open&plan=plan2')
  assert.equal(inspectionPlanId('/points/p?plan=plan2'), '')
  assert.deepEqual(inspectionDraftConflicts(draft, { ...entry, planId, typeId: 't2' }), ['检查类型', '检查计划'])
  assert.deepEqual(inspectionDraftConflicts({ ...draft, planId: '' }, entry), ['检查计划'])
})

test('reselecting a checklist item keeps the edited form, adding another creates a new one', () => {
  const key = inspectionItemKey('t', 0, '门窗')
  const existing = { itemKey: key, description: '门框破损', requirement: '', photos: [{id: 'a'}] }
  const blank = { description: '', requirement: '', photos: [] }
  assert.equal(reusableIssueForm([blank, existing], key, false), existing)
  assert.equal(reusableIssueForm([blank, existing], key, true), undefined)
  assert.equal(reusableIssueForm([blank, existing], inspectionItemKey('t', 1, '门窗'), false), blank)
  assert.equal(reusableIssueForm([{ ...blank, photos: [{}] }, existing], inspectionItemKey('u', 0, '门窗'), false), undefined)
})
