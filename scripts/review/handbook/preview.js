'use strict'
const get = (id) => document.getElementById(id)
const links = Array.from(document.querySelectorAll('nav a'))
const frames = Array.from(document.querySelectorAll('figure'))
const picker = get('choose')
let selected = 0
let mobile = matchMedia('(max-width:760px)').matches
function render() {
  const frame = frames[selected]
  frames.forEach((node, n) => {
    node.hidden = n !== selected
  })
  links.forEach((a, n) => {
    if (n === selected) a.setAttribute('aria-current', 'page')
    else a.removeAttribute('aria-current')
  })
  picker.selectedIndex = selected
  const item = links[selected],
    rail = document.querySelector('nav')
  if (rail.clientHeight && rail.scrollHeight > rail.clientHeight) {
    if (selected === 0) rail.scrollTop = 0
    else if (item.offsetTop < rail.scrollTop) rail.scrollTop = Math.max(0, item.offsetTop - 12)
    else if (item.offsetTop + item.offsetHeight > rail.scrollTop + rail.clientHeight)
      rail.scrollTop = item.offsetTop + item.offsetHeight - rail.clientHeight + 12
  }
  const label = frame.dataset.label
  const detail = frame.dataset.detail
  const images = frame.querySelectorAll('img')
  images[0].hidden = mobile
  images[1].hidden = !mobile
  get('current').textContent = String(selected + 1).padStart(2, '0')
  get('name').textContent = label
  get('desc').textContent = detail
  get('desktop').setAttribute('aria-pressed', String(!mobile))
  get('mobile').setAttribute('aria-pressed', String(mobile))
  get('prev').disabled = selected === 0
  get('next').disabled = selected === frames.length - 1
  get('photo').classList.toggle('phone', mobile)
  get('photo').setAttribute('aria-label', '放大' + label + (mobile ? '手机' : '电脑') + '截图')
  get('source').textContent =
    (mobile ? '手机' : '电脑') + ' · ' + images[Number(mobile)].getAttribute('width') + ' px　演示数据'
  document.title = label + ' · 实验室门户验收'
}
function jump(n) {
  if (n < 0 || n >= frames.length) return
  selected = n
  render()
  history.replaceState(null, '', '#' + links[n].hash.slice(1))
  window.scrollTo(0, 0)
}
function restore() {
  selected = Math.max(
    0,
    links.findIndex((l) => l.hash === location.hash),
  )
  render()
}
links.forEach((a, n) =>
  a.addEventListener('click', (event) => {
    event.preventDefault()
    jump(n)
  }),
)
picker.addEventListener('change', () => jump(picker.selectedIndex))
get('desktop').onclick = () => {
  mobile = false
  render()
}
get('mobile').onclick = () => {
  mobile = true
  render()
}
get('prev').onclick = () => jump(selected - 1)
get('next').onclick = () => jump(selected + 1)
function openImage() {
  const image = frames[selected].querySelectorAll('img')[Number(mobile)]
  get('large').src = image.src
  get('large').alt = image.alt
  get('photoLabel').textContent = get('name').textContent + ' · 原图'
  get('full').showModal()
  document.querySelector('.oversize').scrollLeft = 0
  get('full').scrollTop = 0
}
get('zoom').onclick = get('photo').onclick = openImage
get('help').onclick = () => get('scope').showModal()
document.querySelectorAll('dialog').forEach((d) => {
  d.querySelector('.close').onclick = () => d.close()
  d.addEventListener('click', (e) => {
    if (e.target !== d) return
    const b = d.getBoundingClientRect()
    if (e.clientX < b.left || e.clientX > b.right || e.clientY < b.top || e.clientY > b.bottom) d.close()
  })
})
window.addEventListener('hashchange', restore)
document.addEventListener('keydown', (event) => {
  if (
    event.ctrlKey ||
    event.metaKey ||
    event.altKey ||
    event.shiftKey ||
    event.target === picker ||
    document.querySelector('dialog[open]')
  )
    return
  if (event.key !== 'ArrowRight' && event.key !== 'ArrowLeft') return
  event.preventDefault()
  jump(selected + (event.key === 'ArrowRight' ? 1 : -1))
})
restore()
