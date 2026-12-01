import { readFileSync } from 'node:fs'
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { WorkspaceRuntime } from '../components/WorkspaceRuntime'
import { HomeCard } from '../components/HomeCard'
import { useVisibleMeRefresh } from '../hooks/useVisibleMeRefresh'
import ready from '../fixtures/r21/home-longhorn-ready.json'
import rawWorkspaces from '../fixtures/resources/workspaces-own-synthetic.json'
import rawConnections from '../fixtures/resources/connections-synthetic.json'
import { WorkspacesPage } from '../pages/WorkspacesPage'

const evidence=JSON.parse(readFileSync(process.env.R31_API_RESPONSE!, 'utf8'))
const {reload, holder}=vi.hoisted(()=>({reload:vi.fn(),holder:{value:null as any}}))
vi.mock('../portal/PortalProvider',()=>({usePortal:()=>holder.value??({reload})}))
beforeEach(()=>{holder.value=null})

describe('R31 actual API and refresh boundaries',()=>{
 it('renders the unchanged actual Policy response including zero GPUs',()=>{
  render(<WorkspaceRuntime runtime={evidence} error={null} loading={false}/>)
  expect(screen.getByText(/未分配 GPU/)).toBeInTheDocument()
  expect(screen.getByText(/含文件缓存/)).toBeInTheDocument()
 })
 it('does not call normal filesystem overhead an old pre-expansion size',()=>{
  const home={...ready,quota:{...ready.quota,hard_limit_bytes:100*1024**3},disk_usage:{status:'stale',total_bytes:98.4*1024**3,used_bytes:1024,available_bytes:98.3*1024**3,observed_at:'2026-12-01T11:00:00Z',source:'coder_agent'}} as any
  render(<HomeCard home={home} limitBytes={100*1024**3}/>)
  expect(screen.queryByText(/更可能是扩容前旧样本/)).not.toBeInTheDocument()
 })
 it('marks retained fresh runtime values as historical after a refresh failure',()=>{
  // Bridge only this status test's legacy GPU reader; the actual-response test above stays unmodified.
  const runtime={...evidence,gpus:Object.assign([...evidence.gpus],{status:'fresh',items:[]}),gpus_status:'none',memory:{...evidence.memory,includes_cache:true}}
  render(<WorkspaceRuntime runtime={runtime} error={new Error('offline')} loading={false}/>)
  expect(screen.queryByText(/实时观测/)).not.toBeInTheDocument()
 })
 it('coalesces focus and visibility refreshes and stops after unmount',()=>{
  vi.useFakeTimers();reload.mockClear()
  const original=Object.getOwnPropertyDescriptor(document,'visibilityState')
  Object.defineProperty(document,'visibilityState',{configurable:true,value:'visible'})
  const Host=()=>{useVisibleMeRefresh();return null}
  const {unmount}=render(<Host/>)
  act(()=>{document.dispatchEvent(new Event('visibilitychange'));window.dispatchEvent(new Event('focus'))})
  expect(reload.mock.calls.length).toBeLessThanOrEqual(1)
  unmount();reload.mockClear();act(()=>{vi.advanceTimersByTime(120000)})
  expect(reload).not.toHaveBeenCalled()
  if(original)Object.defineProperty(document,'visibilityState',original)
  vi.useRealTimers()
 })
 it('a hidden older request cannot overwrite a newer response after becoming visible',async()=>{
  const original=Object.getOwnPropertyDescriptor(document,'visibilityState')
  Object.defineProperty(document,'visibilityState',{configurable:true,value:'visible'})
  const pending:((value:any)=>void)[]=[]
  const list=JSON.parse(JSON.stringify(rawWorkspaces))
  holder.value={api:{
   listMyWorkspaces:vi.fn().mockResolvedValue(list),
   getWorkspaceConnections:vi.fn().mockResolvedValue(rawConnections),
   getWorkspaceUsage:vi.fn(()=>new Promise(resolve=>pending.push(resolve))),
  },me:{subject:{coder_user_id:list.items[0].owner_id},home:{status:'READY'}}}
  const {unmount}=render(<WorkspacesPage/>)
  try {
   await screen.findByText(list.items[0].name)
   fireEvent.click(screen.getAllByRole('button',{name:'查看连接方式'})[0])
   await waitFor(()=>expect(pending.length).toBe(1))
   act(()=>{Object.defineProperty(document,'visibilityState',{configurable:true,value:'hidden'});document.dispatchEvent(new Event('visibilitychange'))})
   act(()=>{Object.defineProperty(document,'visibilityState',{configurable:true,value:'visible'});document.dispatchEvent(new Event('visibilitychange'))})
   await waitFor(()=>expect(pending.length).toBe(2))
   const snapshot=(usage:number)=>({...evidence,workspace_id:list.items[0].id,cpu:{...evidence.cpu,usage_vcpu:usage}})
   await act(async()=>pending[1](snapshot(6.1)))
   expect(screen.getByText(/^6\.1 \/ /)).toBeInTheDocument()
   await act(async()=>pending[0](snapshot(1.1)))
   expect(screen.getByText(/^6\.1 \/ /)).toBeInTheDocument()
   expect(screen.queryByText(/^1\.1 \/ /)).not.toBeInTheDocument()
  } finally {
   unmount()
   if(original)Object.defineProperty(document,'visibilityState',original)
  }
 })
 it('an old account response cannot reappear after changing account',async()=>{
  let finishOld:(value:any)=>void=()=>{}
  const list=JSON.parse(JSON.stringify(rawWorkspaces))
  const oldApi={listMyWorkspaces:vi.fn().mockResolvedValue(list),
   getWorkspaceConnections:vi.fn().mockResolvedValue(rawConnections),
   getWorkspaceUsage:vi.fn(()=>new Promise(resolve=>{finishOld=resolve})),}
  holder.value={api:oldApi,me:{subject:{coder_user_id:list.items[0].owner_id},home:{status:'READY'}}}
  const {rerender,unmount}=render(<WorkspacesPage/>)
  try {
   await screen.findByText(list.items[0].name)
   fireEvent.click(screen.getAllByRole('button',{name:'查看连接方式'})[0])
   await waitFor(()=>expect(oldApi.getWorkspaceUsage).toHaveBeenCalledTimes(1))
   holder.value={api:{listMyWorkspaces:vi.fn().mockResolvedValue({items:[],next_cursor:null})},
    me:{subject:{coder_user_id:'22222222-2222-4222-8222-222222222222'},home:{status:'READY'}}}
   rerender(<WorkspacesPage/>)
   await waitFor(()=>expect(screen.queryByText(list.items[0].name)).not.toBeInTheDocument())
   await act(async()=>finishOld({...evidence,cpu:{...evidence.cpu,usage_vcpu:7.7}}))
   expect(screen.queryByText(/^7\.7 \/ /)).not.toBeInTheDocument()
  } finally {unmount()}
 })
})
