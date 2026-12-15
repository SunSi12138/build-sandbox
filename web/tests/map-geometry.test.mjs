import assert from 'node:assert/strict'
import test from 'node:test'
import { auditGridCoverage, measureMapPath, prepareMapArea } from '../app/utils/mapGeometry.ts'

const square = (x, y, size) => [[x,y],[x+size,y],[x+size,y+size],[x,y+size],[x,y]]
const point = (x, y) => ({ type: 'Point', coordinates: [[x,y]] })
const polygon = coordinates => ({ type: 'Polygon', coordinates })
const multi = (...areas) => ({ type: 'MultiPolygon', coordinates: areas[0], areas })

test('selection includes the border, enclosing and intersecting places, and any part of a multi-area place', () => {
  const selection = prepareMapArea([square(0,0,2)])
  assert.ok(selection.intersects(point(1,1)))
  assert.ok(selection.intersects(point(2,1)))
  assert.ok(selection.intersects(point(0,0)))
  assert.equal(selection.intersects(point(-1,1)), false)
  assert.ok(selection.intersects(polygon(square(-1,-1,4))))
  assert.ok(selection.intersects(polygon([[-1,1],[3,1],[3,1.5],[-1,1.5]])))
  assert.ok(selection.intersects(multi(square(4,4,1),square(1,1,0.5))))
  assert.equal(selection.intersects(polygon(square(4,4,1))), false)
})

test('a grid must cover every part of a place, including edges crossing concave boundaries', () => {
  const grid = prepareMapArea([square(0,0,2), square(3,0,2)])
  assert.ok(grid.covers(point(3,2)))
  assert.ok(grid.covers(multi(square(0,0,2),square(4,1,1))))
  assert.equal(grid.covers(multi(square(0,0,2),square(8,1,1))), false)
  assert.equal(grid.covers(polygon([[1,1],[4,1],[4,2],[1,2]])), false)
  assert.equal(grid.covers(polygon([[2,1],[3,1],[3,2],[2,2]])), false)
  const concave = prepareMapArea([[[0,0],[4,0],[4,4],[2,2],[0,4]]])
  assert.equal(concave.covers(polygon([[1,2.7],[3,2.7],[2,1]])), false)
})

test('distance uses great-circle metres and closed paths report perimeter and square metres', () => {
  const distance = measureMapPath([[0,0],[1,0]], false)
  assert.ok(Math.abs(distance.length - 111195) < 1)
  assert.equal(distance.area, 0)
  const ring = square(0,0,1)
  const result = measureMapPath(ring, true)
  assert.ok(Math.abs(result.area - 12363718145) < 2)
  assert.ok(Math.abs(result.length - 444763) < 2)
  assert.deepEqual(result, measureMapPath(ring.slice(1), true))
  assert.ok(Math.abs(result.area - measureMapPath(ring.reverse(), true).area) < 1)
})

test('grid checks include known ancestors without flagging missing boundaries or looping on broken parent links', () => {
  const grids = [
    { id:'child', name:'Child', shape:polygon(square(0,0,3)) },
    { id:'parent', name:'Parent', shape:polygon(square(0,0,2)) }
  ]
  const hierarchy = [
    { id:'child', parentId:'parent' },
    { id:'parent', parentId:'child' },
    { id:'unknown' }
  ]
  const places = [
    { communityId:'child', shape:point(1,1) },
    { communityId:'child', shape:point(2.5,1) },
    { communityId:'child', shape:point(4,4) },
    { communityId:'unknown', shape:point(1,1) }
  ]
  const { outside, missing } = auditGridCoverage(places, grids, hierarchy)
  assert.deepEqual(outside, [
    { place:places[1], grids:['Parent'] },
    { place:places[2], grids:['Child','Parent'] }
  ])
  assert.deepEqual([...missing], ['unknown'])
})
