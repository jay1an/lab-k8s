import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import meBasic from '../fixtures/me/me-basic.json'
import { trainingRequest } from '../lib/trainingCapacity'
import { formatGrantPeriod } from '../lib/format'

const state = vi.hoisted(() => ({api:null as any}))
vi.mock('../api', async () => {
  const old = await vi.importActual<typeof import('../api')>('../api')
  return {...old, createPortalApi:async()=>state.api,readPortalEnv:()=>({mode:'live',persona:null,scenario:'fresh'})}
})
const me = {...meBasic, grants:[], csrf_token:'qa'}
const pool = 'gpu-standard'
const subject_id = me.subject.coder_user_id
const spec = {gpu_standard:1,gpu_premium:0,cpu_millicores:0,memory_bytes:0}
const pending = {id:'r1',subject_id,pool,spec,status:'PENDING',gpu_scope:'tier_extra',duration_seconds:7200,
  reason:'图像分类', created_at:new Date().toISOString()}
const approved = {...pending,status:'APPROVED',grant_id:'g1'}
const grant = {id:'g1',request_id:'r1',subject_id,state:'ACTIVE',valid_from:new Date(Date.now()-60000).toISOString(),
  valid_until:new Date(Date.now()+7200000).toISOString(),uses_consumed:0,remaining_cards:1,
  spec:{pool,gpu_scope:'tier_extra',max_spec:spec,max_concurrent:1,max_uses:10}}
const caps = {enabled:true,max_minutes:1440,max_active:1,gpu_count:1,gpu_type:'tesla-t4-16gb'}
const empty = async () => ({items:[]})
function visit(path = trainingRequest()) {
  window.history.replaceState({}, '', '/lab'+path)
  return render(<App />)
}
const task = { name:'新建 GPU 任务' }
beforeEach(() => {
  state.api = {
    getMe:vi.fn(async()=>me), setCsrfToken:vi.fn(), trainingCapabilities:vi.fn(async()=>caps),
    listTrainingJobs:vi.fn(empty), submitTraining:vi.fn(), getTrainingJob:vi.fn(), cancelTraining:vi.fn(),
    listMyRequests:vi.fn(empty), listMyGrants:vi.fn(async()=>({items:[grant]})), listGPUTypes:vi.fn(empty),
    getRequest:vi.fn(async()=>approved), createRequest:vi.fn(async()=>({...pending, gpu_scope:'training'})),
  }
})
afterEach(() => {
  expect(state.api.submitTraining).not.toHaveBeenCalled()
  cleanup()
})

describe('单卡任务授权', () => {
  it('相同本地日期只展示一次，跨午夜保留两天', () => {
    const shown = (from:string, until:string) => formatGrantPeriod(from,until).replace(/\s/g,' ')
    expect(shown('2026-12-23T16:18:00Z','2026-12-23T17:18:00Z')).toBe('2026/12/24 00:18 至 01:18')
    expect(shown('2026-12-23T15:18:00Z','2026-12-23T16:18:00Z')).toBe('2026/12/23 23:18 至 2026/12/24 00:18')
  })
  it('读取申请失败时可以重试，避免重复申请',async()=>{
    state.api.listMyRequests.mockRejectedValueOnce(new Error('offline'))
    visit()
    const retry=await screen.findByRole('button',{name:'重试'})
    expect(screen.queryByRole('button',{name:'提交申请'})).toBeNull()
    fireEvent.click(retry)
    expect(await screen.findByRole('button',{name:'提交申请'})).toBeEnabled()
    expect(state.api.createRequest).not.toHaveBeenCalled()
  })
  it('查询没有返回前不开放重复申请，慢查询时焦点切换不会重复发起请求', async () => {
    let finish!: (value: unknown) => void
    state.api.listMyRequests.mockReturnValueOnce(new Promise(resolve => { finish = resolve }))
    visit('/training/new')
    const project = await screen.findByLabelText('项目目录')
    fireEvent.change(project, { target: { value: 'labs/my-project' } })
    await waitFor(() => expect(state.api.listMyRequests).toHaveBeenCalledTimes(1))
    expect(screen.queryByRole('link', { name: '申请 GPU' })).toBeNull()
    expect(screen.getByText('正在查询申请…')).toBeVisible()
    fireEvent.focus(window)
    expect(state.api.listMyRequests).toHaveBeenCalledTimes(1)
    await act(async () => finish({ items: [{ ...pending, gpu_scope: 'training' }] }))
    expect(await screen.findByRole('link', { name: '查看训练申请' })).toBeVisible()
    expect(screen.queryByRole('link', { name: '申请 GPU' })).toBeNull()
    expect(project).toHaveValue('labs/my-project')
    expect(state.api.createRequest).not.toHaveBeenCalled()
  })

  it('已确认无待审申请时，后台复查保留当前入口，查询失败和重试期间都不使用旧结果', async () => {
    visit('/training/new')
    const entry = await screen.findByRole('link', { name: '申请 GPU' })
    let fail!: () => void
    state.api.listMyRequests.mockReturnValueOnce(new Promise((_, reject) => {
      fail = () => reject(new Error('offline'))
    }))
    fireEvent.focus(window)
    await waitFor(() => expect(state.api.listMyRequests).toHaveBeenCalledTimes(2))
    expect(screen.getByRole('link', { name: '申请 GPU' })).toBe(entry)
    await act(async () => fail())
    const retry = await screen.findByRole('button', { name: '重试' })
    expect(screen.queryByRole('link', { name: '申请 GPU' })).toBeNull()
    let finish!: (value: unknown) => void
    state.api.listMyRequests.mockReturnValueOnce(new Promise(resolve => { finish = resolve }))
    fireEvent.click(retry)
    expect(screen.queryByRole('link', { name: '申请 GPU' })).toBeNull()
    await act(async () => finish({ items: [] }))
    expect(await screen.findByRole('link', { name: '申请 GPU' })).toBeVisible()
    expect(state.api.createRequest).not.toHaveBeenCalled()
  })

  it('只建议时长，不转交项目、参数和其他配置', async () => {
    visit('/training/new')
    fireEvent.change(await screen.findByLabelText('项目目录'),{target:{value:'labs/private'}})
    fireEvent.change(screen.getByLabelText('运行命令'),{target:{value:'python private.py'}})
    fireEvent.change(screen.getByLabelText('最长运行时间（分钟）'),{target:{value:'125'}})
    const request = await screen.findByRole('link',{name:'申请 GPU'})
    expect(request).toHaveAttribute('href','/lab/requests/new?pool=gpu-standard&for=training&minutes=125')
    expect(request).toHaveAttribute('target','_blank')
    expect(request).toHaveAttribute('rel','noopener noreferrer')
    const approvedRun = {...grant, run_seconds:7500, spec:{...grant.spec, gpu_scope:'training', max_uses:1}}
    state.api.getMe.mockResolvedValue({...me,grants:[approvedRun]})
    fireEvent.focus(window)
    const use = await screen.findByRole('button',{name:'用单次授权提交'})
    expect(use).toBeEnabled()
    fireEvent.click(use)
    expect(screen.getByRole('dialog')).toHaveTextContent('125 分钟')
    fireEvent.click(screen.getByRole('button', {name:'返回编辑'}))
    expect(screen.getByLabelText('项目目录')).toHaveValue('labs/private')
    expect(screen.getByLabelText('运行命令')).toHaveValue('python private.py')
  })
  it('任务表单打开在另一页的申请，刷新后只恢复本人的最新进度',async()=>{
    const own = {...pending,id:'job',gpu_scope:'training',duration_seconds:7500, spec:{...spec,gpu_standard:2}}
    state.api.listMyRequests.mockResolvedValue({items:[pending,{...own,subject_id:'someone-else',id:'other'},
      {...own,pool:'gpu-premium',id:'other-pool'},own]})
    visit('/training/new')
    fireEvent.change(await screen.findByLabelText('项目目录'),{target:{value:'projects/模型'}})
    const details = await screen.findByRole('link',{name:'查看训练申请'})
    expect(details).toHaveAttribute('href','/lab/requests/job')
    // This older server still exposes only single-card jobs.
    expect(screen.queryByRole('button',{name:'按申请填写'})).toBeNull()
    expect(details).toHaveAttribute('rel','noopener noreferrer')
    expect(screen.getByText('申请待审批 · 2 张 GPU · 2 小时 5 分钟')).toBeInTheDocument()
    expect(screen.queryByText(pending.reason)).toBeNull()
    expect(screen.queryByRole('link',{name:'申请 GPU'})).toBeNull()
    state.api.listMyRequests.mockRejectedValueOnce(new Error('offline')).mockResolvedValue({items:[pending]})
    fireEvent.focus(window)
    const retry = await screen.findByRole('button',{name:'重试'})
    expect(screen.queryByRole('link',{name:'查看训练申请'})).toBeNull()
    fireEvent.click(retry)
    await screen.findByRole('link',{name:'申请 GPU'})
    expect(screen.getByLabelText('项目目录')).toHaveValue('projects/模型')
    expect(state.api.createRequest).not.toHaveBeenCalled()
  })
  it('固定标准单卡，使用原审批接口并允许改时长', async () => {
    visit(trainingRequest(150)+'&gpu_count=8')
    expect(await screen.findByLabelText('运行时长（分钟）')).toHaveValue(150)
    expect(screen.queryByLabelText('整卡数量')).toBeNull()
    expect(screen.queryByLabelText('工作区类型')).toBeNull()
    fireEvent.click(screen.getByRole('button',{name:'2 小时'}))
    fireEvent.change(screen.getByLabelText(/申请用途/),{target:{value:'  图像分类  '}})
    const submit=screen.getByRole('button',{name:'提交申请'})
    fireEvent.click(submit)
    fireEvent.click(submit)
    expect(await screen.findByRole('link',{name:/查看申请/})).toHaveAttribute('href','/lab/requests/r1')
    expect(state.api.createRequest).toHaveBeenCalledTimes(1)
    expect(state.api.createRequest).toHaveBeenCalledWith({pool,duration_seconds:7200,reason:'图像分类',
      gpu_tier:'standard',gpu_scope:'training',gpu_count:1},expect.any(String))
  })
  it('申请双卡只批单卡时，申请记录和实际授权分开显示', async () => {
    const requested = {...approved, spec:{...spec, gpu_standard:2}, gpu_scope:'training'}
    const granted = {...grant, run_seconds:300, spec:{...grant.spec, gpu_scope:'training', max_uses:1}}
    state.api.getRequest.mockResolvedValue(requested)
    state.api.getMe.mockResolvedValue({...me, grants:[granted]})
    visit('/requests/r1')
    expect(await screen.findByRole('heading',{name:'单次训练 · 1 张标准 GPU'})).toBeInTheDocument()
    expect(screen.getByText('部分批准')).toBeInTheDocument()
    expect(screen.getByText('原申请').nextElementSibling).toHaveTextContent('单次训练 · 2 张标准 GPU')
    expect(screen.getByText('最长运行时间').nextElementSibling).toHaveTextContent('5 分钟')
    expect(screen.getByText('可开始时段')).toBeInTheDocument()
    expect(screen.queryByText('最迟结束')).toBeNull()
  })
  it('已调度的任务显示截止时间，不再给出开始入口', async () => {
    const dispatched = {...grant, state:'IN_USE', run_seconds:300, dispatched_at:grant.valid_from,
      run_deadline:grant.valid_until, spec:{...grant.spec, gpu_scope:'training',max_uses:1}}
    state.api.getRequest.mockResolvedValue({...approved,gpu_scope:'training'})
    state.api.getMe.mockResolvedValue({...me, grants:[dispatched]})
    visit('/requests/r1')
    expect(await screen.findByText('调度时间')).toBeInTheDocument()
    expect(screen.getByText('最迟结束')).toBeInTheDocument()
    expect(screen.queryByText('可开始时段')).toBeNull()
    expect(screen.queryByRole('link',task)).toBeNull()
  })
  it('已有工作区申请仍可申请单次训练', async () => {
    state.api.listMyRequests.mockResolvedValue({items:[pending]})
    visit()
    expect(await screen.findByRole('button',{name:'提交申请'})).toBeEnabled()
    expect(screen.queryByRole('link',{name:'查看申请'})).toBeNull()
  })
  it('同时有两种待审申请时显示训练申请', async () => {
    state.api.listMyRequests.mockResolvedValue({items:[pending, {...pending,id:'job',gpu_scope:'training'}]})
    visit()
    expect(await screen.findByText('该资源池已有待审批申请')).toBeInTheDocument()
    expect(screen.getByRole('link',{name:'查看申请'})).toHaveAttribute('href','/lab/requests/job')
    expect(screen.queryByRole('button',{name:'提交申请'})).toBeNull()
    expect(state.api.createRequest).not.toHaveBeenCalled()
  })
  it('审批通过后切回申请标签页，无需再次申请', async () => {
    visit()
    expect(await screen.findByRole('button',{name:'提交申请'})).toBeEnabled()
    state.api.getMe.mockResolvedValue({...me,grants:[grant]})
    fireEvent.focus(window)
    expect(await screen.findByRole('link',task)).toHaveAttribute('href','/lab/training/new')
    expect(screen.queryByRole('button',{name:'提交申请'})).toBeNull()
    expect(state.api.createRequest).not.toHaveBeenCalled()
  })
  it('有基础卡时，旧的任务申请链接直接指向训练表单', async () => {
    state.api.getMe.mockResolvedValue({...me,usage:{...me.usage,limits:{...me.usage.limits,gpu_standard:1}}})
    visit()
    await screen.findByText('已有匹配的训练额度')
    expect(screen.getByRole('link',task)).toHaveAttribute('href','/lab/training/new')
    expect(state.api.listMyRequests).not.toHaveBeenCalled()
  })
  it('训练未开通时不显示训练申请入口，普通多卡申请保留', async () => {
    state.api.trainingCapabilities.mockResolvedValue({...caps,enabled:false})
    visit()
    await screen.findByText('当前账号未开通 GPU 任务')
    expect(state.api.listMyRequests).not.toHaveBeenCalled()
    cleanup()
    visit('/requests/new?pool=gpu-standard')
    expect(await screen.findByLabelText('整卡数量')).toHaveValue(1)
    fireEvent.click(screen.getByRole('button',{name:'增加一张'}))
    expect(screen.getByLabelText('整卡数量')).toHaveValue(2)
  })
  it('资源池关闭时不自动改成其他类型', async () => {
    state.api.getMe.mockResolvedValue({...me,pools:me.pools.filter(p=>p.id!==pool)})
    visit()
    await screen.findByText('训练资源暂未开放')
    expect(state.api.createRequest).not.toHaveBeenCalled()
  })
  it('审批后在申请和授权详情都能直达训练，保留交互工作区', async () => {
    state.api.getMe.mockResolvedValue({...me,grants:[grant]})
    state.api.getRequest.mockResolvedValueOnce(pending)
    visit('/requests/r1')
    fireEvent.click(await screen.findByRole('button',{name:'刷新申请'}))
    expect(await screen.findByRole('link',task)).toHaveAttribute('href','/lab/training/new')
    cleanup()
    visit('/grants')
    expect(await screen.findByRole('link',task)).toHaveAttribute('href','/lab/training/new')
    expect(screen.getByRole('link',{name:'创建工作区'})).toHaveAttribute('href','/lab/workspaces/new?pool=gpu-standard')
  })
  it.each([{state:'REVOKED'}, {valid_until:grant.valid_from}, {workspace_id:'busy'}, {remaining_cards:0},
    {uses_consumed:10},{spec:{...grant.spec,pool:'gpu-premium'}},{spec:{...grant.spec,gpu_scope:'tier'}}])(
    '不可用于任务的授权不展示直达按钮 %#',async patch=>{
      const other={...grant,...patch}
      state.api.getMe.mockResolvedValue({...me,grants:[other]})
      state.api.listMyGrants.mockResolvedValue({items:[other]})
      visit('/requests/r1')
      await screen.findByText('临时授权')
      expect(screen.queryByRole('link',task)).toBeNull()
      cleanup()
      visit('/grants')
      await screen.findByRole('link',{name:'查看申请'})
      expect(screen.queryByRole('link',task)).toBeNull()
  })
  it('授权页不能通过历史申请使用其他人的授权', async () => {
    state.api.getMe.mockResolvedValue({...me,grants:[{...grant,subject_id:'other'}]})
    visit('/requests/r1')
    await waitFor(()=>expect(screen.getByText('当前授权状态暂不可用')).toBeInTheDocument())
    expect(screen.queryByRole('link',task)).toBeNull()
  })
})
