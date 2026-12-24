(() => {
  'use strict'

  function mount() {
    const root = document.getElementById('lab-picker')
    if (!root) return
    const { purpose, ticket } = root.dataset
    const get = name => document.getElementById('pick-' + name)
    const list = get('list')
    const state = get('state')
    const search = get('search')
    const select = get('select')
    const more = get('more')
    const project = purpose === 'project'
    const titles = { projects: '我的项目', exchange: '我的实验文件' }
    const drives = root.querySelectorAll('.pick-drives button')
    let drive = root.dataset.drive === 'projects' && drives.length ? 'projects' : 'exchange'
    let path = ''
    let count = 0
    let page
    let active
    let timer

    function button(label, click, style = '') {
      const el = document.createElement('button')
      el.type = 'button'
      el.className = style
      el.textContent = label
      el.addEventListener('click', click)
      return el
    }

    // The lab portal handles the fragment locally and sends it to the initiating
    // tab. No cookies, directory contents, or arbitrary destinations cross sites.
    function finish(folder, script = '') {
      const response = { ticket, purpose }
      if (folder) {
        if (!page || active) return
        Object.assign(response, { owner: page.owner, path: folder, script, requirements: page.requirements })
        if (drive === 'projects') response.source = drive
      }
      const result = encodeURIComponent(JSON.stringify(response))
      location.replace('https://coder.lab.apple1ab.site/lab/training/new#picked=' + result)
    }

    function breadcrumbs() {
      const bar = get('path')
      const parts = path ? path.split('/') : []
      const go = index => load(parts.slice(0, index).join('/'))
      list.setAttribute('aria-label', titles[drive])
      drives.forEach(tab => tab.setAttribute('aria-pressed', String(tab.dataset.drive === drive)))
      bar.replaceChildren(button(titles[drive], () => go(0)))
      parts.forEach((part, i) => {
        bar.append(' / ', button(part, () => go(i + 1)))
      })
      bar.lastElementChild.setAttribute('aria-current', 'page')
      get('files').href = OC.generateUrl('/apps/files/files') + '?dir=' +
        encodeURIComponent('/' + titles[drive] + (path ? '/' + path : ''))
    }

    function row(item) {
      const folder = item.type === 'folder'
      const target = path ? path + '/' + item.name : item.name
      const entry = document.createElement('div')
      entry.className = 'pick-row'
      const open = button('', () => folder ? load(target) : finish(path, item.name), 'pick-open')
      const label = document.createElement('bdi')
      label.textContent = item.name
      const ns = 'http://www.w3.org/2000/svg'
      const icon = document.createElementNS(ns, 'svg')
      icon.setAttribute('viewBox', '0 0 24 24')
      icon.setAttribute('aria-hidden', 'true')
      const shape = document.createElementNS(ns, 'path')
      shape.setAttribute('d', folder
        ? 'M3 7V5a1 1 0 0 1 1-1h5l3 3h8a1 1 0 0 1 1 1v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7Zm0 2h18'
        : 'M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8Zm0 0v6h6M10 12l-2 2 2 2m4-4 2 2-2 2')
      icon.append(shape)
      open.append(icon, label)
      entry.append(open)
      if (!folder || !project) {
        const choose = button(folder ? '选用' : '使用脚本', () =>
          folder ? finish(target) : finish(path, item.name), 'pick-use')
        choose.setAttribute('aria-label', (folder ? '选用目录 ' : '使用脚本 ') + item.name)
        entry.append(choose)
      } else {
        const arrow = document.createElement('span')
        arrow.textContent = '›'
        arrow.setAttribute('aria-hidden', 'true')
        entry.append(arrow)
      }
      return entry
    }

    async function load(next, append = false) {
      window.clearTimeout(timer)
      active?.abort()
      const request = new AbortController()
      active = request
      const deadline = window.setTimeout(() => request.abort(), 20000)
      if (next !== path) {
        search.value = ''
        root.scrollTop = 0
      }
      path = next
      breadcrumbs()
      if (!append) {
        list.replaceChildren()
        count = 0
        page = null
      }
      state.textContent = '正在读取…'
      list.setAttribute('aria-busy', 'true')
      list.inert = true
      select.disabled = true
      more.hidden = true
      try {
        const response = await fetch(OC.generateUrl('/apps/portal_link/pick/list'), {
          method: 'POST', cache: 'no-store', redirect: 'error', credentials: 'same-origin',
          headers: {requesttoken: document.head.dataset.requesttoken || OC.requestToken, 'X-Requested-With': 'XMLHttpRequest'},
          body: new URLSearchParams({ purpose, path, drive, query: search.value.trim(), offset: String(count) }),
          signal: request.signal,
        })
        if (!response.ok) throw response.status
        const result = await response.json()
        if (active !== request) return
        // An older server can only serve the exchange drive.
        if ((result.drive ?? 'exchange') !== drive || (append && result.owner !== page?.owner)) throw 409
        page = result
        count += result.items.length
        list.append(...result.items.map(row))
        more.hidden = !result.more
        select.disabled = !path
        select.textContent = project ? '选择此项目' : '选择此目录'
        state.textContent = count === 0 ? (search.value.trim() ? '没有匹配的文件夹或脚本' : !path
          ? '先在“' + titles[drive] + '”里上传一个文件夹。' : project ? '这里没有可选的 Python 脚本。' : '这里没有下一级文件夹。')
          : project && result.script ? '将使用 ' + result.script + '，也可以选择其他脚本。' : ''
      } catch (error) {
        if (active !== request) return
        page = null
        list.replaceChildren()
        state.textContent = error === 404 ? '找不到这个目录，请核对网盘账号或返回上一级。'
          : '无法读取文件列表，请刷新重试。'
      } finally {
        window.clearTimeout(deadline)
        if (active === request) {
          active = null
          list.removeAttribute('aria-busy')
          list.inert = false
        }
      }
    }

    if (!ticket || !['input', 'project'].includes(purpose)) {
      state.textContent = '请从门户的训练页面重新选择。'
      get('cancel').onclick = () => window.close()
      return
    }
    const previous = new Map()
    drives.forEach(tab => {
      tab.onclick = () => {
        const next = tab.dataset.drive
        if (drive === next || !Object.hasOwn(titles, next)) return
        previous.set(drive, path)
        drive = next
        search.value = ''
        root.scrollTop = 0
        load(previous.get(drive) || '')
      }
    })
    get('cancel').onclick = () => finish()
    get('reload').onclick = () => load(path)
    select.onclick = () => finish(path, project ? page?.script : '')
    more.onclick = () => load(path, true)
    search.addEventListener('input', () => {
      window.clearTimeout(timer)
      timer = window.setTimeout(() => load(path), 250)
    })
    load('')
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', mount, {once:true})
  else mount()
})()
