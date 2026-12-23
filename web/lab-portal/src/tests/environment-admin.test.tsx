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

const template='11111111-1111-4111-8111-111111111111'
const digest='registry.lab.internal/course/python@sha256:'+'a'.repeat(64)
function stubVersion(invalid=false) {
  const read=vi.fn(async(input:string)=>{
    const data=input.endsWith('/rich-parameters') ? [
      {name:'environment',options:[{value:'py3'}]},
      {name:'gpu_count',options:[{value:'0'}]},
    ] : input.startsWith('/api/v2/templates/') ? {id:template,name:'lab-cpu',active_version_id:templateVersion}
      : {id:templateVersion,template_id:template,archived:invalid,job:{status:'succeeded'}}
    return new Response(JSON.stringify(data),{status:200})
  })
  vi.stubGlobal('fetch',read)
  return read
}
describe('环境版本管理',()=>{
  beforeEach(()=>{
    window.history.replaceState({},'','/lab/admin/environments')
    Object.assign(state.api,{
      adminCreateEnvironment:vi.fn(async(body)=>({...body,versions:[]})),
      adminCreateEnvironmentVersion:vi.fn(async(id,body)=>({...body,environment_id:id,status:'draft'})),
      adminSetEnvironmentVersionStatus:vi.fn(async(_,id,status)=>({...current,version_id:id,status})),
      adminPublishEnvironmentVersion:vi.fn(async(_,id)=>({...current,version_id:id})),
    })
  })
  afterEach(()=>vi.unstubAllGlobals())
  it('分清创建入口、历史发布与旧草稿，取消弃用后不更新状态',async()=>{
    render(<App/>)
    const live=(await screen.findByText('当前可创建')).closest('details')!
    expect(live).toHaveTextContent('v3')
    expect(screen.getByText('v2').closest('details')).toHaveTextContent('已发布')
    expect(screen.getByText('v4').closest('details')).toHaveTextContent('发布资料不完整')
    expect(within(screen.getByText('v4').closest('details')!).queryByRole('button')).not.toBeInTheDocument()
    fireEvent.click(live.querySelector('summary')!)
    fireEvent.click(within(live).getByRole('button',{name:'弃用'}))
    expect(screen.getByText('当前创建入口正在使用这个版本')).toBeInTheDocument()
    expect(screen.getByRole('button',{name:'确认弃用'})).toBeDisabled()
    click('取消')
    expect(state.api.adminSetEnvironmentVersionStatus).not.toHaveBeenCalled()
    fireEvent.click(within(live).getByRole('button',{name:'撤销'}))
    fill(/操作理由/,' 回退到旧环境 ')
    click('确认撤销')
    await waitFor(()=>expect(state.api.adminSetEnvironmentVersionStatus).toHaveBeenCalledWith('cpu-dev','b1','revoked','回退到旧环境',expect.any(String)))
  })
  it('完整草稿可以单独确认发布，弃用后只能撤销',async()=>{
    const draft={...current,status:'draft',image_ref:digest,coder_template_id:template,build_evidence:'build #1',verification_evidence:'lab #2'}
    state.api.adminListEnvironments=vi.fn(async()=>({items:[{...catalog,versions:[draft,{...current,version_id:'b0',version_label:'v1',status:'deprecated'}]}]}))
    render(<App/>)
    const v=(await screen.findByText('草稿')).closest('details')!
    fireEvent.click(v.querySelector('summary')!)
    fireEvent.click(within(v).getByRole('button',{name:'发布'}))
    expect(screen.getByRole('button',{name:'确认发布'})).toBeDisabled()
    fill(/操作理由/,'已验证')
    click('确认发布')
    await waitFor(()=>expect(state.api.adminPublishEnvironmentVersion).toHaveBeenCalledWith('cpu-dev','b1','已验证',expect.any(String)))
    expect(screen.getByText('v1').closest('details')).not.toHaveTextContent('发布')
  })
  it('不发送格式错误、重复 ID 或服务端长度超限的名称',async()=>{
    render(<App/>)
    await screen.findByText('当前可创建')
    click('新建环境')
    const button=screen.getByRole('button',{name:'创建环境'})
    fill(/环境名称/,'新环境')
    for(const id of ['cpu-dev','Bad id','a','a@b']){
      fill(/环境 ID/,id)
      expect(button).toBeDisabled()
    }
    fill(/环境 ID/,'cpu-new')
    fill(/环境名称/,'长'.repeat(75))
    expect(button).toBeDisabled()
    fill(/环境名称/,' 参考环境 ')
    fireEvent.click(button)
    await waitFor(()=>expect(state.api.adminCreateEnvironment).toHaveBeenCalledWith(
      {environment_id:'cpu-new',name:'参考环境',series:'cpu-dev',description:undefined},expect.any(String)))
  })
  it('不可变记录要求固定镜像、真实模板绑定和两项记录。修改版本会撤销上次匹配',async()=>{
    const read=stubVersion()
    render(<App/>)
    fireEvent.click(await screen.findByRole('button',{name:'登记新版本'}))
    const submit=screen.getByRole('button',{name:'登记版本'})
    fill(/版本标签/,'v5')
    fill(/镜像完整地址/,'registry.lab.internal/course/python:latest')
    fill(/Coder 模板版本 ID/,templateVersion)
    click('核对模板')
    await screen.findByText(/当前模板版本/)
    expect(read).toHaveBeenCalledTimes(3)
    expect(submit).toBeDisabled()
    fill(/构建记录/,'build #1')
    fill(/启动验证记录/,'lab #2')
    expect(submit).toBeDisabled()
    fill(/镜像完整地址/,digest)
    expect(submit).toBeEnabled()
    fill(/Coder 模板版本 ID/,'bad')
    expect(submit).toBeDisabled()
    fill(/Coder 模板版本 ID/,templateVersion)
    click('核对模板')
    await screen.findByText(/当前模板版本/)
    fireEvent.click(submit)
    fireEvent.click(submit)
    await waitFor(()=>expect(state.api.adminCreateEnvironmentVersion).toHaveBeenCalledTimes(1))
    expect(state.api.adminCreateEnvironmentVersion).toHaveBeenCalledWith('cpu-dev',{
      version_label:'v5',image_ref:digest,coder_template_id:template,coder_template_version_id:templateVersion,
      creation_options:[mapping],build_evidence:'build #1',verification_evidence:'lab #2',
    },expect.any(String))
    expect(state.api.adminPublishEnvironmentVersion).not.toHaveBeenCalled()
  })
  it('已归档的模板版本不能登记',async()=>{
    const read=stubVersion(true)
    render(<App/>)
    fireEvent.click(await screen.findByRole('button',{name:'登记新版本'}))
    fill(/Coder 模板版本 ID/,templateVersion)
    click('核对模板')
    await screen.findByText(/模板版本已归档/)
    expect(read).toHaveBeenCalledTimes(1)
    expect(screen.getByRole('button',{name:'登记版本'})).toBeDisabled()
  })
})
