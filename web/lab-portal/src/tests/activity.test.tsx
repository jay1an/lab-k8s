import { MemoryRouter } from './MemoryRouter'
import { Route, Routes } from 'react-router-dom'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { AccessRequest } from '../api/types'
import { RequestDetailPage } from '../pages/RequestDetailPage'
import { RequestsPage } from '../pages/RequestsPage'
import { GrantsPage } from '../pages/GrantsPage'

const api = vi.hoisted(() => ({
  listMyRequests: vi.fn(), getRequest: vi.fn(), getMe: vi.fn(), cancelRequest: vi.fn(),
  listGPUTypes: vi.fn(), listMyGrants: vi.fn(),
}))
const subject = { coder_user_id: 'learner' }
vi.mock('../portal/PortalProvider', () => ({ usePortal: () => ({ api, me: {subject} }) }))

const item: AccessRequest = {
  id:'own', subject_id:'learner', pool:'gpu-standard', status:'PENDING', reason:'运行验证',
  spec:{cpu_millicores:1000,memory_bytes:2*1024**3,gpu_standard:1,gpu_premium:0},
  created_at:'2026-12-01T00:00:00Z', duration_seconds:3600,
}
function detail() {
  render(<MemoryRouter initialEntries={['/requests/own']}><Routes>
    <Route path="/requests/:requestId" element={<RequestDetailPage />} />
  </Routes></MemoryRouter>)
}
beforeEach(() => {
  vi.resetAllMocks()
  api.getRequest.mockResolvedValue(item)
  api.listGPUTypes.mockResolvedValue({ items:[] })
})

describe('自己的申请与授权', () => {
  it('分页后更改筛选立即隐藏旧记录，重置游标且忽略先前的响应', async () => {
    let finish: (value:unknown) => void = () => {}
    api.listMyRequests.mockResolvedValueOnce({ items:[item], next_cursor:'after_1' })
      .mockImplementationOnce(() => new Promise(resolve => { finish = resolve }))
      .mockResolvedValueOnce({ items:[] })
    render(<MemoryRouter><RequestsPage /></MemoryRouter>)
    await screen.findByText(item.reason!)
    fireEvent.click(screen.getByText('下一页'))
    await waitFor(() => expect(api.listMyRequests).toHaveBeenLastCalledWith({cursor:'after_1',status:undefined,limit:12}))
    fireEvent.click(screen.getByRole('button',{name:'已过期'}))
    await screen.findByText('暂无已过期记录')
    expect(api.listMyRequests).toHaveBeenLastCalledWith({cursor:undefined,status:['EXPIRED'],limit:12})
    finish({items:[item]})
    await waitFor(() => expect(screen.queryByText(item.reason!)).toBeNull())
    expect(screen.queryByText('上一页')).toBeNull()
  })

  it('后端混入过期授权时，生效中视图不提供创建入口', async () => {
    api.listMyGrants.mockResolvedValue({items:[{id:'grant',subject_id:'learner',state:'EXPIRED'}]})
    render(<MemoryRouter initialEntries={['/grants?status=ACTIVE']}><GrantsPage /></MemoryRouter>)
    await screen.findByText('暂无生效中记录')
    expect(api.listMyGrants).toHaveBeenCalledWith({cursor:undefined,state:['ACTIVE'],limit:12})
    expect(screen.queryByText('创建工作区')).toBeNull()
  })

  it('只读取当前申请对应的授权，批准记录不会被当作有效授权', async () => {
    api.getRequest.mockResolvedValue({...item,status:'APPROVED',grant_id:'grant'})
    api.getMe.mockResolvedValue({subject,grants:[
      {id:'other',subject_id:'learner',request_id:'other',state:'ACTIVE'},
      {id:'grant',subject_id:'learner',request_id:'own',state:'REVOKED',revoke_reason:'已结题'},
    ]})
    detail()
    await screen.findByText('已结题')
    expect(screen.getByText('已批准')).toBeInTheDocument()
    expect(screen.getByText('已撤销')).toBeInTheDocument()
    expect(screen.queryByText('生效中')).toBeNull()
    expect(screen.queryByRole('button',{name:'撤回申请'})).toBeNull()
  })

  it('撤回前确认，失败重试复用请求编号，成功后更新状态', async () => {
    api.cancelRequest.mockRejectedValueOnce(new Error('network')).mockImplementationOnce(async () => {
      const result={...item,status:'CANCELLED'}
      api.getRequest.mockResolvedValue(result)
      return result
    })
    detail()
    fireEvent.click(await screen.findByRole('button',{name:'撤回申请'}))
    expect(api.cancelRequest).not.toHaveBeenCalled()
    const box = within(screen.getByRole('dialog'))
    fireEvent.change(box.getByRole('textbox'), {target:{value:' 调整规格 '}})
    fireEvent.click(box.getByRole('button',{name:'撤回申请'}))
    await box.findByRole('alert')
    fireEvent.click(box.getByRole('button',{name:'撤回申请'}))
    await screen.findByText('已撤回')
    expect(api.cancelRequest).toHaveBeenCalledTimes(2)
    expect(api.cancelRequest.mock.calls[0]).toEqual(['own','调整规格',expect.any(String)])
    expect(api.cancelRequest.mock.calls[0]).toEqual(api.cancelRequest.mock.calls[1])
    expect(screen.queryByRole('dialog')).toBeNull()
  })

  it('撤回与审批同时发生时，使用服务器的最终结果', async () => {
    api.cancelRequest.mockImplementation(async () => {
      api.getRequest.mockResolvedValue({...item,status:'APPROVED'})
      throw new Error('already approved')
    })
    detail()
    fireEvent.click(await screen.findByRole('button',{name:'撤回申请'}))
    fireEvent.click(within(screen.getByRole('dialog')).getByRole('button',{name:'撤回申请'}))
    await screen.findByText('已批准')
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(screen.queryByText('已撤回')).toBeNull()
  })
})
