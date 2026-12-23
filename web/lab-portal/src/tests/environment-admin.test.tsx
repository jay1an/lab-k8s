import {cleanup, fireEvent, render, screen, waitFor, within} from '@testing-library/react'
import {afterEach,beforeEach,describe,expect,it,vi} from 'vitest'
import observed from '../fixtures/r13-observed-state.json'
import type { Environment, EnvironmentVersion, ImageRequest } from '../api/environments'
const state = vi.hoisted(()=>({api:null as any}))
vi.mock('../api',async()=>{
  const actual=await vi.importActual<typeof import('../api')>('../api')
  return {...actual,createPortalApi:vi.fn(async()=>state.api),readPortalEnv:()=>({mode:'live',persona:null,scenario:'fresh'})}
})
import App from '../App'
const admin=observed.admin_users.find(u=>u.subject.username==='r8-admin')!
const me={...admin,subject:{...admin.subject,is_admin:true},csrf_token:'qa'}
const student=observed.admin_users.find(u=>u.subject.username==='r8-member')!
const ticket:ImageRequest={request_id:'r1',requester_id:student.subject.coder_user_id,status:'pending',purpose:'文字分类',
  base_environment:'cpu-dev',packages:[{name:'transformers',version:'4.40'}]}
const templateVersion='ff123456-1111-4111-8111-111111111111'
const mapping={pool:'cpu',template_slug:'lab-cpu',coder_environment_value:'py3',gpu_type_ids:[],max_gpu_cards:0}
const image={...mapping,kind:'official',label:'实验环境',environment:'py3',template_version_id:templateVersion,default:true,jupyter:true}
const current:EnvironmentVersion={version_id:'b1',environment_id:'cpu-dev',version_label:'v3',status:'published',
  coder_template_version_id:templateVersion,creation_options:[mapping]}
const catalog:Environment={environment_id:'cpu-dev',name:'实验环境',series:'cpu-dev',versions:[
  {...current,version_id:'b0',version_label:'v2',coder_template_version_id:'old'},current,
  {...current,version_id:'b2',version_label:'v4',status:'draft'},
]}
beforeEach(()=>{
  window.history.replaceState({},'','/lab/admin/image-requests')
  state.api={getMe:vi.fn(async()=>me),setCsrfToken:vi.fn(),getMeta:vi.fn(),
    adminListUsers:vi.fn(async()=>({items:[student]})),
    adminListImageRequests:vi.fn(async()=>({items:[ticket]})),
    adminListEnvironments:vi.fn(async()=>({items:[catalog]})),
    listWorkspaceImages:vi.fn(async()=>({items:[image]})),
    listGPUTypes:vi.fn(async()=>({items:[{type_id:'tesla-t4',product_name:'T4',tier:'standard'}]})),
    adminReviewImageRequest:vi.fn(async()=>({...ticket,status:'approved'})),
    adminProgressImageRequest:vi.fn(async(_:string,status:string,__ :string,version:string|null)=>
      ({...ticket,status,delivered_environment_version_id:version})),
  }
})
afterEach(cleanup)

function click(name:string) { fireEvent.click(screen.getByRole('button',{name})) }
function fill(name:RegExp,value:string) { fireEvent.change(screen.getByLabelText(name),{target:{value}}) }

describe('镜像需求',()=>{
  it('识别申请人和需要的软件，管理员不填写理由无法批准，防止连续提交',async()=>{
    render(<App/>)
    expect(await screen.findByText(/r8-member/)).toBeInTheDocument()
    expect(screen.getByText('transformers 4.40')).toBeInTheDocument()
    click('批准需求')
    const submit=screen.getByRole('button',{name:'确认批准需求'})
    expect(submit).toBeDisabled()
    fill(/审核意见/,' 准备新版 ')
    fireEvent.click(submit)
    fireEvent.click(submit)
    await waitFor(()=>expect(state.api.adminReviewImageRequest).toHaveBeenCalledTimes(1))
    expect(state.api.adminReviewImageRequest).toHaveBeenCalledWith('r1','approve','准备新版',expect.any(String))
    await waitFor(()=>expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  })
  it('只能交付相同基础环境中当前可创建的已发布版本',async()=>{
    state.api.adminListImageRequests=vi.fn(async()=>({items:[{...ticket,status:'testing'}]}))
    render(<App/>)
    fireEvent.click(await screen.findByRole('button',{name:'交付版本'}))
    const dialog=within(screen.getByRole('dialog'))
    const dropdown=await dialog.findByRole('combobox')
    expect(within(dropdown).getAllByRole('option').map(i=>i.textContent)).toEqual(['选择当前可创建的版本','v3'])
    fill(/处理说明/,'已完成试用')
    expect(dialog.getByRole('button',{name:'确认交付版本'})).toBeDisabled()
    fireEvent.change(dropdown,{target:{value:'b1'}})
    click('确认交付版本')
    await waitFor(()=>expect(state.api.adminProgressImageRequest).toHaveBeenCalledWith('r1','available','已完成试用','b1',expect.any(String)))
  })
  it('其他环境有发布记录时也会显示本环境无版本，禁止错误交付',async()=>{
    state.api.adminListImageRequests=vi.fn(async()=>({items:[{...ticket,status:'testing',base_environment:'gpu-new'}]}))
    render(<App/>)
    fireEvent.click(await screen.findByRole('button',{name:'交付版本'}))
    expect(await screen.findByText(/还没有可交付/)).toBeInTheDocument()
    fill(/处理说明/,'核对环境')
    expect(screen.getByRole('button',{name:'确认交付版本'})).toBeDisabled()
    expect(state.api.adminProgressImageRequest).not.toHaveBeenCalled()
  })
  it('已结束的需求不出现输入框或审核动作，失败可以记录重试',async()=>{
    state.api.adminListImageRequests=vi.fn(async()=>({items:[
      {...ticket,status:'cancelled'}, {...ticket,request_id:'r2',status:'failed',purpose:'可重试'}]}))
    render(<App/>)
    await screen.findByText('已取消')
    expect(screen.queryByRole('textbox')).not.toBeInTheDocument()
    expect(screen.queryByRole('button',{name:'批准需求'})).not.toBeInTheDocument()
    click('记录重新构建')
    fill(/处理说明/,'依赖源已恢复')
    click('确认记录开始构建')
    await waitFor(()=>expect(state.api.adminProgressImageRequest).toHaveBeenCalledWith('r2','building','依赖源已恢复',null,expect.any(String)))
  })
})
