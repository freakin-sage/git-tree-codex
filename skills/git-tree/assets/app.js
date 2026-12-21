import {color, draw, label} from './graph.js'

const byId = id => document.getElementById(id)
const dialog = document.querySelector('dialog')
const map = byId('map')
const layouts = ['Branch columns', 'Commit list', 'Metro map']
let state
let remote = false
let selection
let layout = 0
let working = false
let polling = false
let disconnected = false
let byHash = new Map()
let centerCommit

function message(text = '') {
  byId('notice').textContent = text
  byId('notice').hidden = !text
}

function button(parent, text, click, reason = '', style = '') {
  const control = document.createElement('button')
  control.type = 'button'
  control.textContent = text
  control.disabled = Boolean(reason)
  control.title = reason
  control.className = style
  control.onclick = click
  byId(parent).append(control)
  return control
}

function ask(title, detail, options, fields = []) {
  byId('heading').textContent = title
  byId('detail').textContent = detail
  byId('fields').replaceChildren()
  byId('choices').replaceChildren()
  const inputs = fields.map(([key, prompt]) => {
    const label = document.createElement('label')
    label.textContent = prompt
    const input = document.createElement('input')
    input.name = key
    input.required = true
    input.autocomplete = 'off'
    input.maxLength = 4096
    label.append(input)
    byId('fields').append(label)
    return input
  })
  button('choices', 'Cancel', () => dialog.close())
  for (const [text, action, style = 'primary'] of options) {
    button('choices', text, () => {
      if (!dialog.querySelector('form').reportValidity()) return
      dialog.close()
      action(Object.fromEntries(inputs.map(i => [i.name, i.value.trim()])))
    }, '', style)
  }
  dialog.querySelector('form').onsubmit = e => {
    e.preventDefault()
    if (inputs.length) byId('choices').lastElementChild.click()
  }
  dialog.showModal()
  inputs[0]?.focus()
}

async function request(route, data) {
  const headers = {'X-Git-Tree': '1'}
  const options = {headers}
  if (data) {
    headers['Content-Type'] = 'application/json'
    options.method = 'POST'
    options.body = JSON.stringify(data)
  } else if (state) {
    headers['If-None-Match'] = state.version
  }
  const response = await fetch(route, options)
  if (response.status === 304) return null
  const result = await response.json()
  if (!response.ok) throw new Error(result.error || 'Request failed.')
  return result
}

async function refresh() {
  if (polling || working || dialog.open) return
  polling = true
  const mode = remote
  try {
    const next = await request(mode ? 'remote' : 'state')
    if (mode !== remote || working || dialog.open) return
    if (disconnected) message()
    disconnected = false
    if (!next) return
    state = next
    byHash = new Map((state.commits || []).map(c => [c.id, c]))
    if (!byHash.has(selection?.oid) || !state.refs.some(r => r.key === selection.target && (
        state.owners[selection.oid] === r.key || r.tip === selection.oid))) selection = null
    render()
  } catch (error) {
    disconnected = true
    message(error instanceof TypeError ? 'Connection lost. Reopen git-tree if the session expired.' : error.message)
  } finally {
    polling = false
  }
}

async function act(action, values = {}) {
  if (working || disconnected) return
  working = true
  byId('workspace').inert = true
  byId('create').disabled = true
  message(action === 'fetch' ? 'Fetching remote branches…' : 'Updating repository…')
  try {
    const result = await request('action', {...values, action, remote, version: state.version})
    selection = null
    message(result.message)
  } catch (error) {
    message(error.message)
  } finally {
    working = false
    byId('workspace').inert = false
    byId('create').disabled = false
    await refresh()
  }
}

function commit(destination) {
  const fields = [['message', 'Commit message']]
  if (state.detached) fields.push(['name', 'New branch name'])
  const detail = state.detached ? 'Create a branch here and commit all changes.'
    : 'Commit all changes on ' + state.branch + ', including untracked files.'
  ask('New commit', detail, [[destination ? 'Commit and move' : 'Commit', values =>
    destination ? act('go', {...destination, choice: 'commit', ...values}) : act('commit', values)]], fields)
}

function go() {
  const destination = selection
  if (!state.dirty) return act('go', destination)
  ask('Uncommitted changes', 'Save your changes here and restore them when you return, or commit them before moving.', [
    ['Move without committing', () => act('go', {...destination, choice: 'save'})],
    ['Commit and move', () => commit(destination), '']
  ])
}

function uniqueCount(ref) {
  const elsewhere = new Set()
  const pending = state.refs.filter(r => r !== ref && !r.remote).map(r => r.tip)
  while (pending.length) {
    const oid = pending.pop()
    if (oid && !elsewhere.has(oid)) {
      elsewhere.add(oid)
      pending.push(...byHash.get(oid).parents)
    }
  }
  const visited = new Set()
  pending.push(ref.tip)
  while (pending.length) {
    const oid = pending.pop()
    if (oid && !visited.has(oid) && !elsewhere.has(oid)) {
      visited.add(oid)
      pending.push(...byHash.get(oid).parents)
    }
  }
  return visited.size
}

function choose(action, refs) {
  function confirm(ref) {
    const name = ref.name
    let detail
    if (action === 'Merge') detail = 'Create a merge commit on ' + state.branch + ' with ' + name + '.'
    if (action === 'Promote') {
      let old = 'old-main'
      let index = 2
      while (state.refs.some(r => r.key === old)) old = 'old-main-' + index++
      detail = 'Rename ' + state.main + ' to ' + old + ' and ' + name + ' to main.'
    }
    if (action === 'Delete') {
      const count = uniqueCount(ref)
      detail = count ? count + ' commit' + (count === 1 ? ' exists' : 's exist') + ' only on this local branch.'
        : 'All commits are also on other local branches.'
    }
    ask(action + ' ' + name + '?', detail, [[action, () => act(action.toLowerCase(), {name}),
      action === 'Delete' ? 'danger' : 'primary']])
  }
  const selected = refs.find(r => r.key === selection?.target)
  if (selected || refs.length === 1) return confirm(selected || refs[0])
  ask(action + ' branch', 'Choose a local branch.', [])
  for (const ref of refs) {
    button('fields', ref.name, () => {
      dialog.close()
      confirm(ref)
    })
  }
}

function actions() {
  const area = byId('actions')
  area.replaceChildren()
  if (state.merging) {
    const link = document.createElement('a')
    const prompt = 'Please resolve the current Git merge conflicts in ' + JSON.stringify(state.folder) +
      '. Stage the resolved files and leave them for me to review before I finish the merge.'
    link.href = 'codex://threads/new?path=' + encodeURIComponent(state.folder) + '&prompt=' + encodeURIComponent(prompt)
    link.textContent = 'Ask Codex to resolve'
    link.className = 'primary'
    area.append(link)
    button('actions', 'Copy request', async () => {
      try {
        await navigator.clipboard.writeText(prompt)
        message('Request copied. Paste it in your Codex chat.')
      } catch {
        ask('Send this to Codex', prompt, [])
      }
    })
    button('actions', 'Finish merge', () => act('finish'))
    button('actions', 'Cancel merge', () => ask('Cancel merge?', 'Discard merge resolutions and return to the pre-merge state.',
      [['Cancel merge', () => act('abort'), 'danger']]))
    return
  }
  const local = state.refs.filter(r => r.tip && !r.key.startsWith(':'))
  const sides = local.filter(r => r.key !== state.main)
  const others = local.filter(r => r.key !== state.branch)
  let reason = ''
  if (!selection) reason = 'Select a commit or branch.'
  else if (selection.target.startsWith(':')) reason = 'Choose a local branch.'
  else if (selection.oid === state.head && selection.target === state.branch &&
           !(state.detached && local.some(r => r.key === state.branch && r.tip === state.head))) reason = 'Already here.'
  button('actions', 'Go here', go, reason, 'primary')
  if (state.saved.includes(state.head) && !state.dirty) {
    button('actions', 'Restore changes', () => act('restore'))
  }
  button('actions', 'New commit', () => commit(), state.dirty ? '' : 'No changes to commit.')
  button('actions', 'New branch', () => ask('New branch', state.head ? 'Start at ' + state.head.slice(0, 7) + ' and switch to it.' : 'Name the initial branch.',
    [['Create', values => act('branch', values)]], [['name', 'Branch name']]))
  button('actions', 'Remove commit', () => ask('Remove ' + state.head.slice(0, 7) + '?',
    'Remove this commit from ' + state.branch + ' and return to its latest commit. Later commits will be replayed.',
    [['Remove', () => act('remove'), 'danger']]), state.removeReason)
  for (const [title, choices] of [['Merge', others], ['Promote', sides], ['Delete', sides.filter(r => r.key !== state.branch)]]) {
    const blocked = title === 'Merge' && (state.dirty || state.detached)
    button('actions', title, () => choose(title, choices), blocked ? 'Move to a clean branch tip first.' :
      choices.length ? '' : 'No eligible branch.')
  }
  if (state.busy) for (const control of area.children) control.disabled = true
}

function select(oid, target) {
  if (!oid || working) return
  selection = {oid, target}
  render()
  map.querySelector('[data-id="' + oid + '"]')?.focus({preventScroll: true})
}

function render() {
  const {repo, head, branch, dirty, folder} = state
  document.title = 'git-tree · ' + folder.split('/').pop()
  byId('workspace').hidden = !repo
  byId('modes').hidden = !repo
  byId('empty').hidden = Boolean(head)
  byId('create').hidden = repo
  byId('folder').textContent = repo ? (dirty ? 'Choose New commit to add your files.' : 'Edit a file to start your history.') : folder
  byId('emptyTitle').textContent = repo ? 'No commits yet' : 'No Git repository here'
  map.hidden = !head
  if (!repo) return
  byId('local').setAttribute('aria-pressed', !remote)
  byId('remote').setAttribute('aria-pressed', remote)
  byId('remote').disabled = !state.origin
  byId('remote').title = state.origin ? 'Show remote-tracking branches' : 'No remote configured'
  const where = byId('where')
  where.replaceChildren('On')
  const current = document.createElement('strong')
  current.textContent = branch || 'Detached HEAD'
  where.append(current)
  if (head) {
    const hash = document.createElement('code')
    hash.textContent = head.slice(0, 7)
    hash.title = byHash.get(head)?.message
    where.append('at', hash)
  }
  if (state.detached && branch) where.append('· older commit')
  const status = document.createElement('span')
  status.className = dirty ? 'gold' : ''
  status.textContent = dirty ? '· Uncommitted changes' : '· Clean'
  where.append(status)
  byId('legend').replaceChildren()
  for (const ref of state.refs) {
    const chip = button('legend', label(state, ref), () => {
      select(ref.tip, ref.key)
      if (ref.tip) centerCommit(ref.tip)
    }, '', 'chip')
    chip.classList.toggle('current', ref.key === (branch || ':head'))
    chip.classList.toggle('remote', ref.remote)
    chip.style.setProperty('--branch', color(ref.key))
    chip.title = ref.name
  }
  const info = byId('selection')
  let text = 'Select a commit or branch'
  if (selection) {
    const ref = state.refs.find(r => r.key === selection.target)
    text = ref.name + ' · ' + selection.oid.slice(0, 7) + ' · ' + byHash.get(selection.oid).message
  }
  if (state.merging) text = 'Merge in progress. Resolve and stage conflicts before finishing.'
  if (state.busy) text = 'Another Git operation is in progress.'
  info.textContent = info.title = text
  actions()
  byId('layout').textContent = layouts[layout] + '  ·  ' + (layout + 1) + '/3'
  const sync = byId('sync')
  sync.replaceChildren()
  if (state.differs) sync.append('Local and ' + state.origin + ' differ. Review before pushing manually.')
  if (remote && state.origin) button('sync', 'Fetch ' + state.origin, () => act('fetch'))
  if (head) centerCommit = draw(map, state, layout, selection?.oid)
}

function changeLayout(delta) {
  layout = (layout + delta + layouts.length) % layouts.length
  render()
  map.scrollTo(layout === 2 ? map.scrollWidth : 0, 0)
}
map.onclick = event => {
  const oid = event.target.closest('[data-id]')?.dataset.id
  if (oid) select(oid, state.owners[oid])
}
map.onkeydown = event => {
  if (['Enter', ' '].includes(event.key) && event.target.dataset.id) {
    event.preventDefault()
    select(event.target.dataset.id, state.owners[event.target.dataset.id])
  }
}
byId('previous').onclick = () => changeLayout(-1)
byId('next').onclick = () => changeLayout(1)
byId('create').onclick = () => act('init')
byId('local').onclick = () => { remote = false; refresh() }
byId('remote').onclick = () => { remote = true; refresh() }
new ResizeObserver(() => {
  if (state?.head) centerCommit = draw(map, state, layout, selection?.oid)
}).observe(map)
refresh()
setInterval(refresh, 2400)
