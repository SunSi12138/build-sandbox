import test from 'node:test'
import assert from 'node:assert/strict'
import { detailReturn, relatedPlace } from './app/utils/detailNavigation.ts'

test('详情返回保留地图视图、标签筛选及场所来源', () => {
  for (const target of ['/tags?tagId=A', '/map?view=list&q=居民楼', '/points/abc?returnTo=%2Fmap%3Fview%3Dlist',
    '/campaigns?pointId=31', '/inspections/1234-5?issue=ab', '/plans', '/reminders?status=open']) {
    assert.equal(detailReturn(target, '/points'), target)
  }
})

test('非业务路径和新建表单回退到列表', () => {
  for (const target of ['', '/campaigns/new?edit=1', '/inspections/new', '/settings', '/points/../../other',
    '//outside.invalid', 'https://outside.invalid', '/map#other', '/tags/subpage']) {
    assert.equal(detailReturn(target, '/points'), '/points')
  }
})

test('从场所进入检查再回到同一场所不会重复嵌套返回参数', () => {
  const original = '/points/31?returnTo=%2Fmap%3Fview%3Dlist'
  assert.equal(relatedPlace('31', original, '/inspections/11'), original)
  assert.deepEqual(relatedPlace('31', '/tags?tagId=A', '/inspections/11?issue=AA'), {
    path: '/points/31', query: { returnTo: '/inspections/11?issue=AA' },
  })
})
