import assert from 'node:assert/strict'
import test from 'node:test'
import { parentCandidates, unitPaths } from './app/utils/placeUnits.ts'

const make = (id, name, parentUnitId = '', archived = false) => ({ id, name, data: { parentUnitId }, archived })
const units = [make('a', '一号楼'), make('b', '二层', 'a'), make('c', '201', 'b'),
  make('d', '二号楼'), make('e', '二层', 'd', true)]

test('相同名称的房间显示完整层级，已停用单元的历史路径仍能读取', () => {
  const paths = unitPaths(units)
  assert.equal(paths.get('c'), '一号楼 / 二层 / 201')
  assert.equal(paths.get('e'), '二号楼 / 二层')
})

test('编辑时排除自身、下级和已停用单元，新建时能选择所有在用单元', () => {
  const ids = id => parentCandidates(units, id).map(item => item.id)
  assert.deepEqual(ids('a'), ['d'])
  assert.deepEqual(ids('b'), ['a', 'd'])
  assert.deepEqual(ids(), ['a', 'b', 'c', 'd'])
})

test('异常父节点和环不会使读取或修改卡住', () => {
  const incomplete = [make('a', '甲', 'b'), make('b', '乙', 'a'), make('c', '丙', 'missing')]
  assert.equal(unitPaths(incomplete).get('c'), '丙')
  assert.deepEqual(parentCandidates(incomplete, 'b').map(item => item.id), ['c'])
})
