import type { MapLegendItem } from './mapTopics'

export function mapScaleBar(metersPerPixel: number, maxPixels: number) {
  const limit = metersPerPixel * maxPixels
  if (!Number.isFinite(limit) || limit <= 0) throw new Error('地图比例尺不可用')
  const unit = 10 ** Math.floor(Math.log10(limit))
  const meters = unit * (limit >= 5 * unit ? 5 : limit >= 2 * unit ? 2 : 1)
  const label = meters >= 1000 ? Number((meters / 1000).toPrecision(3)) + ' 千米' : Number(meters.toPrecision(3)) + ' 米'
  return { pixels: meters / metersPerPixel, label }
}

interface PrintDetails {
  title: string
  legend: MapLegendItem[]
  metersPerPixel: number
  rotation: number
  scale: number
}

// Draw after stitching all tiles. Map resolution is in output pixels, while
// decoration sizes are kept proportional to the live map on high-DPI exports.
export function drawMapDetails(ctx: CanvasRenderingContext2D, options: PrintDetails) {
  const density = Math.min(options.scale, ctx.canvas.width / 320, ctx.canvas.height / 220)
  const width = ctx.canvas.width / density, height = ctx.canvas.height / density
  const ink = '#17211e'
  const font = 'px "Microsoft YaHei", sans-serif'
  const panel = (x: number, y: number, w: number, h: number) => {
    ctx.fillStyle = 'rgba(255,255,255,0.94)'
    ctx.fillRect(x, y, w, h)
    ctx.strokeStyle = '#c4ccc8'
    ctx.lineWidth = 1
    ctx.strokeRect(x, y, w, h)
    ctx.fillStyle = ink
  }
  ctx.save()
  ctx.scale(density, density)
  ctx.textBaseline = 'middle'
  ctx.font = '600 18' + font
  const titleWidth = Math.min(ctx.measureText(options.title).width + 28, width - 148)
  panel((width - titleWidth) / 2, 14, titleWidth, 38)
  ctx.textAlign = 'center'
  ctx.fillText(options.title, width / 2, 33, titleWidth - 20)

  panel(width - 64, 14, 52, 52)
  ctx.save()
  ctx.translate(width - 38, 40)
  ctx.rotate(options.rotation)
  ctx.beginPath()
  ctx.moveTo(0, -9)
  ctx.lineTo(9, 17)
  ctx.lineTo(0, 11)
  ctx.lineTo(-9, 17)
  ctx.closePath()
  ctx.fill()
  ctx.translate(0, -16)
  ctx.rotate(-options.rotation)
  ctx.font = '700 12' + font
  ctx.fillText('N', 0, 0)
  ctx.restore()

  const bar = mapScaleBar(options.metersPerPixel * density, Math.min(148, width * 0.3))
  const boxWidth = Math.max(90, bar.pixels + 24)
  panel(12, height - 58, boxWidth, 46)
  const centerX = 12 + boxWidth / 2
  ctx.font = '600 13' + font
  ctx.fillText(bar.label, centerX, height - 43)
  ctx.strokeStyle = ink
  ctx.lineWidth = 2
  ctx.beginPath()
  ctx.moveTo(centerX - bar.pixels / 2, height - 29)
  ctx.lineTo(centerX - bar.pixels / 2, height - 23)
  ctx.lineTo(centerX + bar.pixels / 2, height - 23)
  ctx.lineTo(centerX + bar.pixels / 2, height - 29)
  ctx.stroke()

  const items = options.legend
  if (items.length) {
    ctx.font = '13' + font
    const available = width - boxWidth - 48
    const longest = items.reduce((w, item) => Math.max(w, ctx.measureText(item.label).width), 70)
    const columnWidth = Math.min(available, 210, longest + 40)
    const maxRows = Math.max(2, Math.floor((height * 0.45 - 16) / 22))
    const columns = Math.max(1, Math.min(Math.ceil(items.length / maxRows), Math.floor(available / columnWidth)))
    const rows = Math.min(maxRows, Math.ceil(items.length / columns))
    const capacity = columns * rows
    const x = width - 12 - columnWidth * columns
    const y = height - 28 - rows * 22
    panel(x, y, columnWidth * columns, rows * 22 + 16)
    ctx.textAlign = 'left'
    items.slice(0, capacity).forEach((item, i) => {
      const left = x + Math.floor(i / rows) * columnWidth
      const middle = y + 19 + i % rows * 22
      if (i === capacity - 1 && items.length > capacity) {
        ctx.fillText('另有 ' + (items.length - i) + ' 类', left + 10, middle, columnWidth - 16)
        return
      }
      ctx.fillStyle = item.color
      ctx.fillRect(left + 10, middle - 5, 11, 11)
      ctx.fillStyle = ink
      ctx.fillText(item.label, left + 28, middle, columnWidth - 36)
    })
  }
  ctx.restore()
}
