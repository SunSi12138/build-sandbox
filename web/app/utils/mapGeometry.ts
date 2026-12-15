import type { GeoShape } from '../types/community'

export type SpatialTool = 'box' | 'polygon' | 'line' | 'area'
export interface SpatialResult { kind: SpatialTool, coordinates: number[][] }

const radians = Math.PI / 180
const radius = 6371008.8

// Input coordinates are longitude/latitude, not projected map pixels.
export function measureMapPath(path: number[][], closed: boolean) {
  let length = 0, area = 0
  for (let i = 0; i < path.length - (closed ? 0 : 1); i++) {
    const a = path[i]!, b = path[(i + 1) % path.length]!
    const lat = a[1]! * radians, next = b[1]! * radians
    const delta = (b[0]! - a[0]!) * radians
    const lon = Math.atan2(Math.sin(delta), Math.cos(delta))
    const h = Math.sin((next - lat) / 2) ** 2 + Math.cos(lat) * Math.cos(next) * Math.sin(lon / 2) ** 2
    length += 2 * radius * Math.asin(Math.sqrt(Math.min(1, h)))
    if (closed) area += lon * (Math.sin(lat) + Math.sin(next))
  }
  return { length, area: Math.abs(area) * radius ** 2 / 2 }
}

type XY = number[]
type Ring = XY[]
const epsilon = 1e-10
const cross = (x: number, y: number, u: number, v: number) => x * v - y * u

function prepareRing(path: Ring) {
  const first = path[0]!, last = path[path.length - 1]!
  const vertices = first[0] === last[0] && first[1] === last[1] ? path.slice(0, -1) : path
  let west = Infinity, south = Infinity, east = -Infinity, north = -Infinity
  const edges = vertices.map((a, index) => {
    const b = vertices[(index + 1) % vertices.length]!
    west = Math.min(west, a[0]!)
    east = Math.max(east, a[0]!)
    south = Math.min(south, a[1]!)
    north = Math.max(north, a[1]!)
    return { a, b, dx: b[0]! - a[0]!, dy: b[1]! - a[1]! }
  })
  function contains([x = NaN, y = NaN]: XY) {
    if (x < west - epsilon || x > east + epsilon || y < south - epsilon || y > north + epsilon) return false
    let inside = false
    for (const { a, b, dx, dy } of edges) {
      if (y < Math.min(a[1]!, b[1]!) - epsilon || y > Math.max(a[1]!, b[1]!) + epsilon) continue
      // A place on the boundary belongs to the area.
      if (x >= Math.min(a[0]!, b[0]!) - epsilon && x <= Math.max(a[0]!, b[0]!) + epsilon
        && Math.abs(cross(dx, dy, x - a[0]!, y - a[1]!)) <= epsilon * (Math.abs(dx) + Math.abs(dy))) return true
      if ((a[1]! > y) !== (b[1]! > y) && x < a[0]! + dx * (y - a[1]!) / dy) inside = !inside
    }
    return inside
  }
  return { vertices, edges, contains, west, south, east, north }
}

type Edge = ReturnType<typeof prepareRing>['edges'][number]
function crossing(left: Edge, right: Edge) {
  const denominator = cross(left.dx, left.dy, right.dx, right.dy)
  if (!denominator) return undefined
  const x = right.a[0]! - left.a[0]!, y = right.a[1]! - left.a[1]!
  const t = cross(x, y, right.dx, right.dy) / denominator
  const u = cross(x, y, left.dx, left.dy) / denominator
  if (t >= 0 && t <= 1 && u >= 0 && u <= 1) return t
}

export function mapAreas(shape: GeoShape) {
  return shape.type === 'MultiPolygon' ? shape.areas ?? [] : [shape.coordinates]
}

// Compile one selection or grid once for all visible places. Polygon matches
// include edge crossings and a selection drawn entirely inside a large place.
export function prepareMapArea(paths: Ring[]) {
  const regions = paths.filter(path => path.length >= 3).map(prepareRing)
  const contains = (p: XY) => regions.some(region => region.contains(p))
  function intersects(shape: GeoShape) {
    if (shape.type === 'Point') return shape.coordinates.some(contains)
    return mapAreas(shape).some(path => {
      const place = prepareRing(path)
      return regions.some(region =>
        region.east >= place.west && region.west <= place.east && region.north >= place.south && region.south <= place.north
        && (place.vertices.some(region.contains) || region.vertices.some(place.contains)
          || place.edges.some(edge => region.edges.some(other => crossing(edge, other) !== undefined))))
    })
  }
  function covers(shape: GeoShape) {
    if (shape.type === 'Point') return shape.coordinates.every(contains)
    return mapAreas(shape).every(path => {
      if (!path.every(contains)) return false
      // Both ends can be inside while the edge crosses a concave notch or
      // the gap between two parts of a grid. Check each intervening interval.
      return prepareRing(path).edges.every(edge => {
        const cuts = [0, 1]
        for (const region of regions) for (const other of region.edges) {
          const t = crossing(edge, other)
          if (t !== undefined && t > 0 && t < 1) cuts.push(t)
        }
        cuts.sort((a, b) => a - b)
        for (let i = 1; i < cuts.length; i++) {
          const t = (cuts[i]! + cuts[i - 1]!) / 2
          if (!contains([edge.a[0]! + t * edge.dx, edge.a[1]! + t * edge.dy])) return false
        }
        return true
      })
    })
  }
  return { intersects, covers }
}
