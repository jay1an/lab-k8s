// Exercise the built portal, including its real transport, file picker and
// cancellation. Only deterministic bytes and intercepted responses are used.
const assert = require('node:assert/strict')
const { createHash, randomUUID } = require('node:crypto')
const { launchPreview } = require('./launch.cjs')
const { fixture, portalPage } = require('./portal.cjs')
const [dist, out] = process.argv.slice(2)
const chunk = 8 * 1024 * 1024
const bytes = Buffer.alloc(chunk + 1024 * 1024, 42)
const images = '/personal-images'
const busy = { status: 503, json: { code: 'UNAVAILABLE', retryable: true, message: 'busy' } }

function uploadScenario(mode) {
  const id = randomUUID()
  const api = images + '/' + id
  const me = fixture('me/me-basic')
  me.csrf_token = randomUUID()
  const state = { creates: 0, puts: [], finishes: 0, revokes: 0 }
  const image = {
    id,
    source: 'upload',
    name: '',
    status: 'uploading',
    pool: 'cpu',
    visibility: 'private',
    size_bytes: bytes.length,
    offset: 0,
    chunk_hashes: [],
    allow_public: false,
    created_at: new Date().toISOString(),
  }
  const caps = {
    enabled: true,
    upload_enabled: true,
    cpu_only: true,
    private_only: true,
    chunk_bytes: chunk,
    max_bytes: 2 ** 31,
    registries: [],
  }
  const pages = {
    '/workspace-images': { items: [] },
    '/image-requests': { items: [], next_cursor: null },
    '/me': me,
    '/environments': { items: [] },
    '/me/storage-access': { projects: true },
    '/training/capabilities': { enabled: true },
    [images + '/capabilities']: caps,
  }
  const respond = async (method, key, req, params) => {
    if (method === 'GET') {
      if (key === images) return { json: { items: state.creates ? [image] : [] } }
      if (key === api) return { json: image }
      if (Object.hasOwn(pages, key)) return { json: pages[key] }
      return
    }
    assert.equal(req.headers()['x-lab-csrf'], me.csrf_token)
    if (method === 'POST' && key === images) {
      const body = req.postDataJSON()
      assert.equal(body.size_bytes, image.size_bytes)
      assert.equal(
        body.name,
        mode === 'pause' ? '实验环境-2026-python3.12-cuda12.8-training-image-for-long-names' : '自然语言处理',
      )
      image.name = body.name
      state.creates++
      return { status: 201, json: image }
    }
    if (method === 'PUT' && key === api + '/chunks') {
      const offset = Number(params.get('offset'))
      const data = req.postDataBuffer()
      assert.equal(offset, image.offset)
      assert.ok(data.equals(bytes.subarray(offset, offset + chunk)))
      const hash = createHash('sha256').update(data).digest('hex')
      assert.equal(req.headers()['x-chunk-sha256'], hash)
      state.puts.push(offset)
      if (mode === 'pause' && state.puts.length === 2) return busy
      if (mode === 'cancel' || (mode === 'resume' && state.puts.length === 1)) return busy
      image.offset += data.length
      image.chunk_hashes.push(hash)
      if (mode === 'conflict') {
        image.chunk_hashes.push('0'.repeat(64))
        image.offset = image.size_bytes
      }
      return { json: { offset: image.offset } }
    }
    if (method === 'POST' && key === api + '/complete') {
      assert.equal(image.offset, image.size_bytes)
      if (++state.finishes === 1) return busy
      image.status = 'checking'
      return { json: image }
    }
    if (method === 'POST' && key === api + '/revoke') {
      assert.equal(params.get('expected_status'), 'uploading')
      state.revokes++
      image.status = 'revoked'
      return { json: image }
    }
  }
  return { state, respond }
}

async function check(browser, width, scheme, mode) {
  const { state, respond } = uploadScenario(mode)
  const { page, open, capture, close } = await portalPage(browser, { dist, out, width, scheme, respond })
  try {
    await open('/environments')
    await page.getByRole('button', { name: '导入镜像', exact: true }).click()
    const modal = page.getByRole('dialog')
    assert.equal(await modal.getByRole('combobox').count(), 0)
    if (mode === 'pause') {
      await capture('image-pick')
    } else {
      await modal.getByLabel(/镜像名称/).fill('自然语言处理')
    }
    await modal.getByLabel('选择镜像文件').setInputFiles({
      name: '实验环境-2026-python3.12-cuda12.8-training-image-for-long-names.tar',
      mimeType: 'application/x-tar',
      buffer: bytes,
    })
    await capture('image-selected')
    const failedChunk = ['cancel', 'pause'].includes(mode)
      ? page.waitForResponse((r) => r.url().includes('/chunks?') && r.status() === 503)
      : undefined
    await modal.getByRole('button', { name: '开始导入' }).click()
    if (mode === 'pause') {
      await failedChunk
      await modal.getByRole('button', { name: '暂停' }).click()
      await modal.getByText(/进度已保留/).waitFor()
      await page.waitForTimeout(620)
      assert.deepEqual(state.puts, [0, chunk])
      assert.equal(state.finishes, 0)
      assert.equal(state.revokes, 0)
      await capture('image-paused')
      await modal.getByRole('button', { name: '继续上传' }).click()
      await modal.getByText(/已上传，正在自动检查/).waitFor()
      assert.deepEqual(state.puts, [0, chunk, chunk])
      assert.equal(state.finishes, 2)
    } else if (mode === 'resume') {
      await modal.getByText(/已上传，正在自动检查/).waitFor()
      assert.deepEqual(state.puts, [0, 0, chunk])
      assert.equal(state.finishes, 2)
    } else if (mode === 'cancel') {
      await failedChunk
      await modal.getByRole('button', { name: '取消上传' }).click()
      await modal
        .getByText(/已取消/)
        .first()
        .waitFor()
      await page.waitForTimeout(600)
      assert.deepEqual(state.puts, [0])
      assert.equal(state.revokes, 1)
      assert.equal(await modal.getByText('已提交').count(), 0)
      assert.equal(state.finishes, 0)
    } else {
      const reason = modal.getByText(/已上传内容不一致/)
      await reason.waitFor()
      const message = await reason.boundingBox()
      const footer = await modal.locator('.modal-footer').boundingBox()
      assert.ok(message.y >= 0 && message.y + message.height <= footer.y, 'error hidden by buttons')
      assert.deepEqual(state.puts, [0])
      assert.equal(state.finishes, 0)
    }
    assert.equal(await modal.getByRole('progressbar').count(), 0)
    assert.equal(state.creates, 1)
    await capture('image-' + mode)
    console.log('PASS personal image', mode, width, scheme)
  } finally {
    await close()
  }
}

async function main() {
  const browser = await launchPreview()
  try {
    await check(browser, 1360, 'light', 'resume')
    await check(browser, 390, 'dark', 'conflict')
    await check(browser, 320, 'light', 'cancel')
    await check(browser, 375, 'light', 'pause')
  } finally {
    await browser.close()
  }
}
main().catch((error) => {
  console.error(error)
  process.exitCode = 1
})
