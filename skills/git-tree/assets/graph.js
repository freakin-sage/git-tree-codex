const palette = ['#62adff', '#ff84ad', '#60d9ae', '#c79aff', '#ffab65', '#55dcdc', '#e1d369']
const colors = new Map()
export function color(key) {
  if (!colors.has(key)) {
    const i = colors.size
    colors.set(key, palette[i] || 'hsl(' + (i * 137.5 % 360) + ', 75%, 72%)')
  }
  return colors.get(key)
}

export function label(state, ref) {
  return (ref.key === state.main ? '★ ' : '') + ref.name
}

function escape(text) {
  return text.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;')
}

const measure = document.createElement('canvas').getContext('2d')
measure.font = '600 12px system-ui'
const textWidth = text => Math.ceil(measure.measureText(text).width)
const chipWidth = text => textWidth(text) + 20

function chip(state, ref, x, y) {
  const title = label(state, ref)
  const current = ref.key === (state.branch || ':head')
  const tint = color(ref.key)
  return `<rect x="${x}" y="${y - 11}" width="${chipWidth(title)}" height="22" rx="11"
    fill="${current ? tint : '#181a20'}" stroke="${tint}" stroke-dasharray="${ref.remote ? '4 3' : 'none'}"/>
    <text x="${x + 10}" y="${y + 4}" style="fill:${current ? '#15171b' : tint};font-weight:600">${escape(title)}</text>`
}

// A merged branch can lose its ref. Reuse a free track for its first-parent
// history so the merge still forks visibly without inventing a local branch.
function tracksFor(state) {
  const lanes = state.refs.filter(ref => ref.tip)
  const track = new Map()
  const parents = new Map(state.commits.map(c => [c.id, c.parents]))
  for (const ref of lanes) {
    let oid = ref.tip
    while (oid && !track.has(oid)) {
      track.set(oid, ref.key)
      oid = parents.get(oid)?.[0]
    }
  }
  const free = []
  const endings = new Map()
  let count = 0
  for (const c of state.commits) {
    for (const id of c.parents) {
      if (track.has(id)) continue
      let key = free.pop()
      if (!key) {
        key = ':merged-' + ++count
        lanes.push({key, name: count === 1 ? 'Merged' : 'Merged ' + count})
      }
      let oid = id
      while (oid && !track.has(oid)) {
        track.set(oid, key)
        const parent = parents.get(oid)?.[0]
        if (!parent || track.has(parent)) endings.set(oid, key)
        oid = parent
      }
    }
    if (endings.has(c.id)) free.push(endings.get(c.id))
  }
  return {lanes, track}
}

export function draw(map, state, layout, selected) {
  const list = layout === 1
  const metro = layout === 2
  const {lanes, track: owners} = tracksFor(state)
  const tags = new Map()
  const laneIndex = new Map()
  const remote = new Set()
  let maxLabel = 0
  lanes.forEach((ref, i) => {
    maxLabel = Math.max(maxLabel, chipWidth(label(state, ref)))
    if (!tags.has(ref.tip)) tags.set(ref.tip, [])
    tags.get(ref.tip).push(ref)
    laneIndex.set(ref.key, i)
    if (ref.remote) remote.add(ref.key)
  })
  const saved = new Set(state.saved)
  if (state.dirty) saved.add(state.head)
  const column = Math.max(136, maxLabel + 24, (map.clientWidth - 2) / lanes.length)
  const track = 76
  const labelSpace = maxLabel + 28
  const listLeft = lanes.length * 23 + 30
  const gap = list ? 39 : 48
  const pos = new Map()
  let axis = metro ? 32 : list ? 26 : 76
  for (const commit of state.commits) {
    const index = laneIndex.get(owners.get(commit.id))
    if (!metro && saved.has(commit.id)) axis += gap
    pos.set(commit.id, metro ? [axis, index * track + 43]
      : [list ? 21 + 23 * index : column * (index + .5) - 20, axis])
    axis += metro ? 62 : gap
  }
  if (metro) {
    for (const point of pos.values()) point[0] = axis - point[0] + labelSpace - 22
  }
  let width = metro ? axis + labelSpace + 28 : list ? listLeft + 150 : column * lanes.length
  const height = metro ? lanes.length * track + 32 : axis
  const background = []
  const edges = []
  const points = []

  function connect(a, b, key, merge = false) {
    const [x, y] = a
    const [u, v] = b
    let path
    if (metro) {
      const k = merge ? u - 35 : x + 35
      path = `M${x} ${y} H${k - 22} C${k + 8} ${y} ${k - 8} ${v} ${k + 22} ${v} H${u}`
    } else {
      const k = merge ? v + 21 : y - 21
      path = `M${x} ${y} V${k + 18} C${x} ${k - 9} ${u} ${k + 9} ${u} ${k - 18} V${v}`
    }
    edges.push(`<path d="${path}" fill="none" stroke="${color(key)}" stroke-width="${key === state.main ? 4 : 2.5}" stroke-dasharray="${remote.has(key) ? '6 5' : 'none'}"/>`)
  }

  lanes.forEach((ref, i) => {
    const tint = color(ref.key)
    const active = ref.key === (state.branch || ':head')
    const [x, y] = pos.get(ref.tip) || []
    const own = !ref.tip || owners.get(ref.tip) === ref.key
    if (metro) {
      const cy = i * track + 43
      background.push(chip(state, ref, 12, cy))
      if (!ref.tip) return
      if (!own) {
        const shift = cy > y ? -1 : 1
        edges.push(`<path d="M${x} ${y} q25 0 25 ${-20 * shift} V${cy + 20 * shift} q0 ${-20 * shift} -25 ${-20 * shift} h-15" stroke="${tint}" fill="none" stroke-width="2" stroke-dasharray="${ref.remote ? '5 4' : 'none'}"/>`)
      }
      points.push(chip(state, ref, Math.max(labelSpace, x - chipWidth(label(state, ref)) / 2), cy - 25))
      width = Math.max(width, x + maxLabel + 16)
    } else if (!list) {
      const cx = (i + .5) * column
      background.push(`<rect x="${column * i + 3}" y="4" width="${column - 6}" height="${Math.max(height, map.clientHeight) - 8}" rx="9" fill="${tint}" opacity="${active ? .115 : .045}"/>`)
      background.push(chip(state, ref, cx - chipWidth(label(state, ref)) / 2, 25))
      if (!own) connect([x, y], [cx - 20, 40], ref.key)
    }
  })

  const fixedPoints = points.length
  const fixedEdges = edges.length
  function paint() {
    // Keep the full geometry, but only mount nodes around the visible rows.
    const offset = metro ? map.scrollLeft : map.scrollTop
    const low = state.commits.length > 150 ? offset - 800 : -Infinity
    const high = state.commits.length > 150 ? offset + (metro ? map.clientWidth : map.clientHeight) + 800 : Infinity
    const axisIndex = metro ? 0 : 1
    points.length = fixedPoints
    edges.length = fixedEdges
    for (const c of state.commits) {
      const key = owners.get(c.id)
      const here = pos.get(c.id)
      const along = here[axisIndex]
      if (metro ? along < low : along > high) break
      c.parents.forEach((parent, i) => {
        const start = pos.get(parent)
        if (start && (metro ? start[0] <= high : start[1] >= low)) {
          connect(start, here, i ? owners.get(parent) : key, i > 0)
        }
      })
      if (along < low || along > high) continue
      drawPoint(c, key)
    }
    map.innerHTML = `<svg width="${width}" height="${height}">${background.join('')}${edges.join('')}${points.join('')}</svg>`
  }

  function drawPoint(c, key) {
    const [x, y] = pos.get(c.id)
    const head = state.head === c.id
    const chosen = selected === c.id
    if (saved.has(c.id)) {
      const px = metro ? x + 26 : x
      const py = metro ? y + 20 : y - gap
      const title = head && state.dirty ? 'Uncommitted changes' : 'Saved changes'
      edges.push(`<path d="M${x} ${y} L${px} ${py}" stroke="var(--gold)" stroke-dasharray="3 3"/>`)
      points.push(`<circle cx="${px}" cy="${py}" r="7" fill="var(--base)" stroke="var(--gold)" stroke-width="2" stroke-dasharray="3 2"><title>${title}</title></circle>`)
      if (list) points.push(`<text x="${listLeft}" y="${py+4}" style="fill:var(--gold)">${title}</text>`)
    }
    let caption = ''
    if (list) {
      let left = listLeft
      for (const ref of tags.get(c.id) || []) {
        caption += chip(state, ref, left, y)
        left += chipWidth(label(state, ref)) + 6
      }
      const title = (head ? 'HEAD · ' : '') + c.message
      caption += `<text x="${left}" y="${y+4}" style="fill:${head ? 'var(--gold)' : 'var(--ink)'}">${escape(title)}</text>`
      width = Math.max(width, left + textWidth(title) + 24)
    } else if (!metro) {
      caption = `<text class="hash" x="${x + 17}" y="${y + 4}" style="fill:var(--muted)">${c.id.slice(0, 7)}</text>`
    }
    if (head && !list) caption += `<text x="${x - 15}" y="${y + 25}" style="font-size:10px;font-weight:650;fill:var(--gold)">HEAD</text>`
    points.push(`<g class="node" role="button" tabindex="0" data-id="${c.id}" aria-label="${c.id.slice(0, 7)}">
      <title>${escape(c.message)} · ${c.id.slice(0, 7)}</title>
      <circle cx="${x}" cy="${y}" r="16" fill="transparent"/>
      ${chosen ? `<circle cx="${x}" cy="${y}" r="15" fill="none" stroke="white" stroke-width="1.6" stroke-dasharray="3 3"/>` : ''}
      ${head ? `<circle cx="${x}" cy="${y}" r="11" fill="#17191e" stroke="var(--gold)" stroke-width="2.5"/>` : ''}
      <circle class="dot" cx="${x}" cy="${y}" r="${key === state.main ? 7 : 6}" fill="${color(key)}"/>
      ${caption}</g>`)
  }
  map.onscroll = null
  if (state.commits.length > 150) {
    let last = metro ? map.scrollLeft : map.scrollTop
    map.onscroll = () => {
      const offset = metro ? map.scrollLeft : map.scrollTop
      if (Math.abs(offset - last) > 400) {
        last = offset
        paint()
      }
    }
  }
  paint()
  return oid => {
    const [x, y] = pos.get(oid)
    map.scrollTo(x - map.clientWidth / 2, y - map.clientHeight / 2)
    paint()
  }
}
