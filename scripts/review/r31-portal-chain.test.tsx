import { readFileSync } from 'node:fs'
import { act, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { WorkspaceRuntime } from '../components/WorkspaceRuntime'
import { HomeCard } from '../components/HomeCard'
import { useVisibleMeRefresh } from '../hooks/useVisibleMeRefresh'
import ready from '../fixtures/r21/home-longhorn-ready.json'

const evidence=JSON.parse(readFileSync(process.env.R31_API_RESPONSE!, 'utf8'))
const {reload}=vi.hoisted(()=>({reload:vi.fn()}))
vi.mock('../portal/PortalProvider',()=>({usePortal:()=>({reload})}))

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
})
