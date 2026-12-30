import { fireEvent, render, screen, within, cleanup } from '@testing-library/react'
import { describe, it, expect, afterEach, vi } from 'vitest'
import { MemoryRouter } from './MemoryRouter'
import type { EnvironmentVersion, WorkspaceImage } from '../api/environments'
import inventory from '../lib/workspace_components.json'
import { componentsFor, componentSummary, findPackages } from '../lib/environmentComponents'
import { installCommand, projectRequirements } from '../lib/projectRequirements'
import { EnvironmentInspector, SelectedEnvironment } from '../components/EnvironmentInspector'
import { InstallNotice, ProjectInstallScope, useProjectInstall } from '../portal/ProjectInstall'
import { environmentLaunch } from '../lib/workspace_catalog'

const choices = inventory.map(entry => {
  const image: WorkspaceImage = {
    pool: entry.pool as WorkspaceImage['pool'], template_slug: entry.template_slug,
    template_version_id: entry.template_version_id, environment: entry.environment, jupyter: entry.jupyter,
    max_gpu_cards: entry.pool === 'cpu' ? 0 : 2, gpu_type_ids: [], label: entry.environment, default: false,
  }
  return { name: image.label, image }
})
const gpu = choices.find(item => item.image.pool === 'gpu-standard')!
const cpu = choices.find(item => item.image.pool === 'cpu' && item.image.jupyter)!
afterEach(cleanup)

describe('实测的基础环境', () => {
  it('只匹配经过核对的模板版本和环境，排除个人镜像和摘要冲突', () => {
    for (const {image} of choices) {
      const current = componentsFor(image)!
      expect(current.tools.Python).toBeTruthy()
      expect(componentSummary(current)).toContain('Python')
      const version = { image_ref: 'test@' + current.image_digest } as EnvironmentVersion
      expect(componentsFor(image, version)).toBe(current)
      expect(componentsFor(image, { ...version, image_ref: 'test@sha256:old' })).toBeUndefined()
      for (const field of ['environment', 'template_slug', 'template_version_id', 'pool']) {
        expect(componentsFor({ ...image, [field]: 'changed' })).toBeUndefined()
      }
      expect(componentsFor({ ...image, jupyter: !image.jupyter })).toBeUndefined()
      expect(componentsFor({ ...image, kind:'personal' })).toBeUndefined()
      expect(componentsFor({ ...image, personal_image_id:'private' })).toBeUndefined()
    }
  })
  it('支持包名大小写、下划线和版本号，不把 GPU 清单套到 CPU', () => {
    const details = componentsFor(gpu.image)!
    expect(findPackages(details, 'ToRcH')).toContainEqual(['torch', details.tools.PyTorch])
    expect(findPackages(details, details.packages.pip!)).toContainEqual(['pip', details.packages.pip])
    expect(findPackages(details, 'jupyter_core')).toContainEqual(['jupyter-core', details.packages['jupyter-core']])
    expect(componentsFor(cpu.image)?.tools.CUDA).toBeUndefined()
  })
  it('在创建表单内核对组件，关闭后仍留在创建页', () => {
    const {rerender} = render(<MemoryRouter><SelectedEnvironment image={gpu.image} /></MemoryRouter>)
    fireEvent.click(screen.getByRole('button', { name: /组件与版本/ }))
    const view = within(screen.getByRole('dialog'))
    fireEvent.change(view.getByRole('searchbox'), { target: { value: 'Torch' } })
    expect(view.getByText('torch')).toBeVisible()
    fireEvent.change(view.getByRole('searchbox'), { target: { value: 'not-installed-package' } })
    expect(view.getByText('没有匹配的预装包')).toBeVisible()
    fireEvent.click(view.getByRole('button', { name:'返回创建' }))
    expect(screen.queryByRole('dialog')).toBeNull()
    rerender(<MemoryRouter><SelectedEnvironment image={{...gpu.image, template_version_id:'future'}} /></MemoryRouter>)
    expect(screen.queryByText(/Python/)).toBeNull()
  })
  it('可换基础环境、编辑、导出项目依赖，命令和包名不写入跳转网址', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined)
    vi.stubGlobal('navigator', { clipboard: { writeText } })
    try {
      render(<MemoryRouter><EnvironmentInspector choices={choices} custom /></MemoryRouter>)
      fireEvent.click(screen.getByRole('button', { name:'自定义环境' }))
      const view = within(screen.getByRole('dialog'))
      fireEvent.change(view.getByRole('combobox'), {target:{value:view.getByRole('option', {name:gpu.name}).getAttribute('value')}})
      const box = view.getByRole('textbox')
      fireEvent.change(box, {target:{value:'--extra-index-url https://example.invalid'}})
      expect(view.getByRole('alert')).toBeVisible()
      expect(view.queryByRole('link', {name:/下载/})).toBeNull()
      fireEvent.change(box, {target:{value:'numpy>=2, <3\n# only a note\npandas'}})
      const link = view.getByRole('link', {name:'下载 requirements.txt'})
      expect(link).toHaveAttribute('download', 'requirements.txt')
      expect(decodeURIComponent(link.getAttribute('href')!.split(',')[1])).toBe('numpy>=2,<3\npandas\n')
      expect(view.getByRole('link',{name:/用此基础环境/})).toHaveAttribute('href', environmentLaunch(gpu.image))
      fireEvent.click(view.getByRole('button', {name:'复制安装命令'}))
      expect(writeText).toHaveBeenCalledWith("python -m pip install 'numpy>=2,<3' 'pandas'")
      await view.findByText('已复制')
      fireEvent.click(view.getByRole('button', {name:'组件与版本'}))
      fireEvent.click(view.getByRole('button', {name:'自定义依赖'}))
      expect(view.getByRole('textbox')).toHaveValue('numpy>=2, <3\n# only a note\npandas')
    } finally {
      vi.unstubAllGlobals()
    }
  })
})

function InstallCheck() {
  const original = useProjectInstall(cpu.image)
  const other = useProjectInstall(gpu.image)
  return <>
    <button onClick={() => original.prepare('pandas # keep private')}>准备</button>
    <button onClick={() => original.created('new')}>模拟创建</button>
    <output>{other.requirements || '另一镜像未配置'}</output>
    <InstallNotice image={cpu.image} />
    <InstallNotice workspace="new" />
    <InstallNotice workspace="other" />
  </>
}

describe('项目依赖', () => {
  it('清单只在同一账号、基础镜像和刚创建的工作区展示，删除提示不执行命令', () => {
    const {rerender} = render(<ProjectInstallScope key="one"><InstallCheck /></ProjectInstallScope>)
    fireEvent.click(screen.getByText('准备'))
    expect(screen.getByText('另一镜像未配置')).toBeInTheDocument()
    expect(screen.getByText("python -m pip install 'pandas'")).toBeVisible()
    expect(screen.queryByText(/private/)).toBeNull()
    fireEvent.click(screen.getByText('模拟创建'))
    expect(screen.getByText('在这个工作区的终端运行')).toBeVisible()
    expect(screen.getAllByText(/pip install/)).toHaveLength(1)
    fireEvent.click(screen.getByText('收起提示'))
    expect(screen.queryByText(/pip install/)).toBeNull()
    fireEvent.click(screen.getByText('准备'))
    rerender(<ProjectInstallScope key="two"><InstallCheck /></ProjectInstallScope>)
    expect(screen.queryByText(/pip install/)).toBeNull()
  })
  it('可以保留常用的版本范围，且不传递注释、索引或脚本', () => {
    const list = projectRequirements('numpy == 2.2.* # sd\nopencv-python>=4.0, <5\npandas~=2.3\npillow!=11.1.0\nfoo==2.7.1+cu128')
    expect(list.lines).toEqual(['numpy==2.2.*','opencv-python>=4.0,<5','pandas~=2.3','pillow!=11.1.0','foo==2.7.1+cu128'])
    expect(installCommand(projectRequirements(''))).toBe('python -m pip install -r requirements.txt')
  })
  it('导出的清单连同换行必须符合独立训练读取上限', () => {
    const lines = Array.from({length:64}, (_,i) => ('pkg' + i).padEnd(255, 'x')).join('\n')
    expect(projectRequirements(lines).lines).toHaveLength(64)
    expect(projectRequirements(lines + 'x').error).toContain('16 KiB')
    expect(projectRequirements(lines + '\n# ' + 'y'.repeat(300)).error).toBeUndefined()
  })
  it.each(['a_b\na-b','numpy==','x==1.*+cpu','x >= 2.*','x~=2','-r local.txt', '--index-url example', 'a; echo 1', 'pip install numpy',
    'a @ http://local', "x' && echo hello", 'git+https://url', 'x$(x)', 'x\n../wheel', 'a'.repeat(257),
    Array.from({length:81}, (_,i) => 'a' + i).join('\n')])('拒绝 %s', text => {
    const parsed = projectRequirements(text)
    expect(parsed.error).toBeTruthy()
    expect(parsed.lines).toHaveLength(0)
  })
})
