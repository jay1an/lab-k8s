import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import App from '../App'
import { parseRepo, ResourceDownload } from '../components/ResourceDownload'

describe('工作区下载', () => {
  it('直接打开下载工具，选择 GitHub 官方 ZIP 或 Git 克隆', async () => {
    window.history.replaceState(null, '', '/lab/guide?mode=fixture&persona=basic&topic=download')
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: '示例仓库' }))
    expect(screen.getByText(/codeload.github.com/)).toBeVisible()
    fireEvent.click(screen.getByRole('button', { name: 'Git 克隆' }))
    expect(screen.getByText('git clone --depth 1 -- https://github.com/octocat/Hello-World.git')).toBeVisible()
    expect(screen.getByRole('button', { name: '复制下载命令' })).toBeVisible()
  })
  it('保留原站点，只在点击后切到同名模型，分开下载目录', () => {
    render(<ResourceDownload />)
    const input = screen.getByLabelText('公开仓库或模型主页')
    fireEvent.change(input, {target: {value: 'https://huggingface.co/Qwen/Qwen2.5-0.5B'}})
    expect(screen.getByText(/hf download/)).toHaveTextContent('--local-dir ./hf/Qwen/Qwen2.5-0.5B')
    expect(screen.queryByRole('link')).toBeNull()
    fireEvent.click(screen.getByRole('button', {name: '魔搭'}))
    expect(screen.getByRole('link')).toHaveAttribute('href', 'https://modelscope.cn/models/Qwen/Qwen2.5-0.5B')
    const file = screen.getByLabelText('指定文件（可选）')
    fireEvent.change(file,{target: {value: 'test/config.json'}})
    expect(screen.getByText(/modelscope download/)).toHaveTextContent('test/config.json --local_dir ./modelscope/Qwen/Qwen2.5-0.5B')
    for (const value of ['--help', '../file', 'x y', 'x;echo', 'a/../b', '/tmp/z', '$USER']) {
      fireEvent.change(file,{target:{value}})
      expect(screen.queryByRole('button',{name:'复制下载命令'})).toBeNull()
    }
    fireEvent.change(input, {target: {value: 'https://huggingface.co/new/repo'}})
    expect(screen.getByText(/hf download/)).toHaveTextContent('new/repo --local-dir ./hf/new/repo')
  })
  it('仅允许受支持站点的公开项目主页', () => {
    expect(parseRepo('https://github.com/a/b.git')).toEqual({ source:'GitHub', id:'a/b' })
    for (const input of ['http://github.com/a/b', 'https://github.com.other/a/b', 'https://x@github.com/a/b',
      'https://github.com/a/b?token=x', 'https://github.com/a/b#abc', 'https://github.com/a/b/tree/sub',
      'https://github.com/a/b%20', 'https://github.com/a/b\nc', 'https://github.com/../b',
      'https://github.com/--help/b', 'https://huggingface.co/datasets/a']) {
      expect(parseRepo(input)).toBeUndefined()
    }
  })
})
