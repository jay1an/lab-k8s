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
    const titles = { projects: '我的项目', exchange: '我的实验文件', datasets: '公共数据集', models: '公共模型' }
    const drives = root.querySelectorAll('.pick-drives button')
    const rootSelect = get('root')
    // Keep only the ancestors of the current folder. Never pass a directory
    // listing to the portal or infer a project from the whole drive.
    const ancestors = new Map()
    let pinned = ''
    let drive = root.dataset.drive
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
    function finish(folder, script = '', single = false) {
      const response = { ticket, purpose }
      if (folder) {
        if (!page || active) return
        const info = project && !single ? ancestors.get(folder) : null
        Object.assign(response, { version: 2, owner: page.owner, path: folder, script, single,
          requirements: !!info?.requirements, data: !!info?.data, source: drive })
      }
      const result = encodeURIComponent(JSON.stringify(response))
      location.replace('https://coder.lab.apple1ab.site/lab/training/new#picked=' + result)
    }

    function chooseScript(script) {
      if (!path) return finish(script, script, true)
      const dir = rootSelect.value
      if (!dir) return finish(path + '/' + script, script.split('/').at(-1), true)
      if (dir && (dir === path || path.startsWith(dir + '/'))) {
        finish(dir, (path + '/' + script).slice(dir.length + 1))
      }
    }

    function rootOptions() {
      if (!project) return
      get('root-field').hidden = !path
      if (!path) return
      const parts = path.split('/')
      const parents = parts.map((_, i) => parts.slice(0, i + 1).join('/'))
      for (const dir of ancestors.keys()) if (!parents.includes(dir)) ancestors.delete(dir)
      if (!parents.includes(pinned)) pinned = ''
      // A nested entry normally belongs to the nearest project with a
      // manifest, data or src directory. A manual root always wins.
      const marked = [...parents].reverse().find(dir => ancestors.get(dir)?.projectRoot)
      const fallback = /^(src|scripts|tools)$/.test(parts.at(-1)) && parents.length > 1 ? parents.at(-2) : path
      rootSelect.replaceChildren(...parents.map(dir => new Option(dir, dir)))
      if (page.script || list.querySelector('.pick-script')) {
        rootSelect.add(new Option('只复制选中的脚本', ''))
      }
      rootSelect.value = pinned || marked || fallback
      rootSelect.disabled = rootSelect.options.length === 1
      rootSelect.onchange = () => {
        pinned = rootSelect.value
        describe()
      }
    }

    function libraryRoot() {
      return !project && !path && (drive === 'datasets' || drive === 'models')
    }

    function describe() {
      select.disabled = (!path && !libraryRoot()) || !page || (project && !rootSelect.value && !page.script)
      select.textContent = libraryRoot() ? '使用 /' + drive
        : !project ? '选择此目录' : page?.script ? '使用推荐脚本' : '选择此项目'
      if (project && path && page?.script) {
        const relative = rootSelect.value ? (path + '/' + page.script).slice(rootSelect.value.length + 1)
          : page.script.split('/').at(-1)
        state.textContent = '推荐入口 · ' + relative
      } else if (!count) {
        state.textContent = search.value.trim() ? '没有匹配的文件夹或脚本'
          : project && path ? '可进入子目录选择脚本，或选用目录后手动填写命令。'
          : project ? '请上传项目文件夹或 Python 脚本。'
          : libraryRoot() ? '可直接使用整个只读目录。' : '这里没有下一级目录。'
      } else {
        state.textContent = project && path ? '选择入口脚本，或选用目录后手动填写命令。' : ''
      }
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
      const library = drive === 'datasets' || drive === 'models'
      get('files').textContent = library ? '在网盘查看' : '去网盘上传'
      get('files').href = OC.generateUrl('/apps/files/files') + '?dir=' +
        encodeURIComponent('/' + (library ? drive : titles[drive]) + (path ? '/' + path : ''))
    }

    function row(item) {
      const folder = item.type === 'folder'
      const target = path ? path + '/' + item.name : item.name
      const entry = document.createElement('div')
      entry.className = folder ? 'pick-row' : 'pick-row pick-script'
      const open = button('', () => folder ? load(target) : chooseScript(item.name), 'pick-open')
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
        const choose = button(folder ? '选用' : path ? '使用脚本' : '只用此脚本', () =>
          folder ? finish(target) : chooseScript(item.name), 'pick-use')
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
      if (!path) {
        pinned = ''
        ancestors.clear()
      }
      if (project) get('root-field').hidden = true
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
          body: new URLSearchParams({ picker: '2', purpose, path, drive, query: search.value.trim(), offset: String(count) }),
          signal: request.signal,
        })
        if (!response.ok) throw response.status
        const result = await response.json()
        if (active !== request) return
        if (result.drive !== drive || (owner && result.owner !== owner)) throw 409
        owner = result.owner
        if (!append) page = result
        if (project && path) ancestors.set(path, page)
        count += result.items.length
        list.append(...result.items.map(row))
        more.hidden = !result.more
        rootOptions()
        describe()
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

    let owner
    get('cancel').onclick = () => finish()
    if (!ticket || !['input', 'project'].includes(purpose) || !Object.hasOwn(titles, drive)) {
      state.textContent = '没有可选目录，请返回任务页手动填写。'
      get('files').hidden = true
      search.disabled = true
      get('reload').disabled = true
      return
    }
    drives.forEach(tab => {
      tab.onclick = () => {
        const next = tab.dataset.drive
        if (drive === next || !Object.hasOwn(titles, next)) return
        drive = next
        search.value = ''
        root.scrollTop = 0
        load('')
      }
    })
    get('reload').onclick = () => load(path)
    select.onclick = () => {
      if (project && page?.script) chooseScript(page.script)
      else finish(project ? rootSelect.value : libraryRoot() ? '.' : path)
    }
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
