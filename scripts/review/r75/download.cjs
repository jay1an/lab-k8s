const assert = require('node:assert/strict')

// Drive the deployed controls without performing any network request for a student's link.
module.exports = async function download(page) {
  const tool = page.locator('.resource-download')
  await tool.getByRole('button', { name: '示例仓库' }).click()
  const script = tool.locator('code')
  assert.match(await script.innerText(), /codeload\.github\.com\/octocat\/Hello-World\/zip\/HEAD/)
  await tool.getByRole('button', { name: 'Git 克隆' }).click()
  assert.match(await script.innerText(), /^git clone --depth 1 -- https:\/\/github\.com\//)
  await tool.getByLabel('公开仓库或模型主页').fill('https://huggingface.co/Qwen/Qwen2.5-0.5B')
  assert.match(await script.innerText(), /hf download Qwen\//)
  await tool.getByRole('button', { name: '魔搭' }).click()
  await tool.getByLabel('指定文件（可选）').fill('config.json')
  assert.match(await script.innerText(), /modelscope download --model Qwen\/Qwen2\.5-0\.5B config\.json/)
  assert.equal(await tool.getByRole('link').getAttribute('href'), 'https://modelscope.cn/models/Qwen/Qwen2.5-0.5B')
  assert(await tool.getByRole('button', { name: '复制下载命令' }).isVisible())
  assert(await tool.evaluate(el => el.scrollWidth <= el.clientWidth + 1))
}
