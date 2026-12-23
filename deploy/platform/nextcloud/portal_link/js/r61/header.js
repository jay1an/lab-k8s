(() => {
  'use strict'

  function mountPortalLink() {
    const actions = document.querySelector('#header > .header-end')
    if (!actions || document.getElementById('lab-portal-return') || !window.OC?.generateUrl) return

    // Resolve locally so the link also works under a Nextcloud webroot.
    // The server route controls the destination. Leave active transfers open.
    const link = document.createElement('a')
    link.id = 'lab-portal-return'
    link.href = OC.generateUrl('/apps/portal_link/')
    link.target = '_blank'
    link.rel = 'noopener noreferrer'
    link.title = '在新标签页打开实验室门户'
    link.setAttribute('aria-label', '实验室门户（新标签页）')
    const full = document.createElement('span')
    full.textContent = '实验室'
    const label = document.createElement('span')
    label.append(full, '门户')

    const ns = 'http://www.w3.org/2000/svg'
    const icon = document.createElementNS(ns, 'svg')
    icon.setAttribute('aria-hidden', 'true')
    icon.setAttribute('viewBox', '0 0 24 24')
    icon.setAttribute('width', '16')
    icon.setAttribute('height', '16')
    const arrow = document.createElementNS(ns, 'path')
    arrow.setAttribute('d', 'M5 19 19 5M7 5h12v12')
    arrow.setAttribute('stroke', 'currentColor')
    arrow.setAttribute('stroke-width', '2')
    arrow.setAttribute('stroke-linecap', 'round')
    arrow.setAttribute('stroke-linejoin', 'round')
    arrow.setAttribute('fill', 'none')
    icon.append(arrow)
    link.append(label, icon)
    actions.prepend(link)
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', mountPortalLink, { once: true })
  } else {
    mountPortalLink()
  }
})()
