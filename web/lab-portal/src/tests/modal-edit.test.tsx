import { useState } from 'react'
import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { Modal } from '../components/ui'

function TestForm() {
  const [value,setValue]=useState('')
  const [open,setOpen]=useState(false)
  const [closed,setClosed]=useState('')
  return <>
    <button onClick={()=>setOpen(true)}>输入</button>
    {open ? <Modal title="撤回申请" onClose={()=>{setClosed(value);setOpen(false)}}>
      <textarea aria-label="原因" value={value} onChange={event=>setValue(event.target.value)} />
    </Modal> : <span>{closed}</span>}
  </>
}

describe('弹窗输入与键盘',()=>{
  it('逐字录入不抢焦点，输入法选词时 Escape 不退出，退出时保留最新回调',()=>{
    render(<TestForm />)
    const original=screen.getByRole('button',{name:'输入'})
    original.focus()
    fireEvent.click(original)
    const field=screen.getByRole('textbox')
    field.focus()
    for(const value of ['补','补充','补充数据']){
      fireEvent.change(field,{target:{value}})
      expect(field).toHaveFocus()
    }
    fireEvent.keyDown(field,{key:'Escape',isComposing:true})
    expect(field).toHaveFocus()
    fireEvent.keyDown(field,{key:'Escape'})
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(original).toHaveFocus()
    expect(screen.getByText('补充数据')).toBeVisible()
  })
})
