import { test } from 'node:test'
import assert from 'node:assert/strict'
import { drawMapDetails, mapScaleBar } from '../app/utils/mapExport.ts'

test('导出比例尺采用易读刻度并随输出像素数变化', () => {
  assert.deepEqual(mapScaleBar(2, 110), { pixels: 100, label: '200 米' })
  assert.deepEqual(mapScaleBar(0.5, 440), { pixels: 400, label: '200 米' })
  assert.deepEqual(mapScaleBar(25, 120), { pixels: 80, label: '2 千米' })
  assert.throws(() => mapScaleBar(0, 100))
})

test('旋转地图只绘制一个指北针、标题和图例，图幅小的时候限制图例长度', () => {
  const labels = [], rotations = []
  const context = new Proxy({
    canvas: { width: 640, height: 440 },
    measureText: text => ({ width: text.length * 13 }),
    fillText: text => labels.push(text),
    rotate: angle => rotations.push(angle),
  }, { get: (object, key) => object[key] ?? (() => {}) })
  const legend = Array.from({ length: 30 }, (_, i) => ({ color: '#087f70', label: '用途' + i }))
  drawMapDetails(context, { title: '排查情况', rotation: 0.8, scale: 2, metersPerPixel: 1, legend })
  assert.deepEqual(rotations, [0.8, -0.8])
  assert.deepEqual(labels.slice(0, 4), ['排查情况', 'N', '100 米', '用途0'])
  assert.match(labels.at(-1), /^另有/)
})
