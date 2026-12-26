import { X } from 'lucide-react'
import type { Services, StudentOptions, Advisor } from '../../api/studentServices'
import { Field } from '../../components/ui'
import './studentServices.css'

export function computeChoice(options: StudentOptions, enabled: boolean) {
  return enabled ? options : { gpus: 0, exchange: false, projects: false, advisors: options.advisors }
}

export function advisorName(person?: Advisor) {
  if (!person) return '原导师（已不在名单）'
  return person.display_name && person.display_name !== person.username
    ? person.display_name+' · '+person.username : person.username
}

type Props = {
  services: Services
  value: StudentOptions
  compute: boolean
  onChange: (value: StudentOptions) => void
  disabled?: boolean
}

export function StudentFields({ services, value, compute, onChange, disabled }: Props) {
  const { advisors, advisors_available: available } = services
  const remaining = advisors.filter(a=>!value.advisors.includes(a.key))
  const add = value.advisors.length > 0
  return <fieldset className="student-fields" aria-label="学生权限" disabled={disabled}>
    <div className="student-controls">
      {compute && <Field label="GPU 权限">
        <select value={value.training ?? value.gpus} onChange={event=>{
          const choice = event.target.value
          const shared = { exchange:value.exchange, projects:value.projects, advisors:value.advisors }
          onChange(choice === 'single' || choice === 'approval'
            ? { ...shared, gpus:0, training:choice } : { ...shared, gpus:Number(choice) })
        }}>
          <option value="single">独立训练 · 1 张 T4 · 8 小时</option>
          <option value="approval">独立训练 · 按次申请</option>
          <option value="1">工作区与训练共用 1 张 T4</option>
          <option value="2">工作区与训练共用 2 张 T4</option>
          <option value="0">仅可申请 GPU 工作区</option>
        </select>
      </Field>}
      <div className="student-advisor">
        <Field label="指导老师">
          <select value="" disabled={!available || !remaining.length || value.advisors.length>=8}
            onChange={event=>{if (event.target.value) onChange({...value,advisors:[...value.advisors,event.target.value]})}}>
            <option value="">{!available ? '名单暂不可用' : !advisors.length ? '暂无可选老师'
              : !add ? '暂不绑定' : !remaining.length || value.advisors.length>=8 ? '已选择' : '添加共同导师'}</option>
            {remaining.map(a=><option key={a.key} value={a.key}>{advisorName(a)}</option>)}
          </select>
        </Field>
        {add && <div className="student-mentors">
          {value.advisors.map(key=>{
            const name = available ? advisorName(advisors.find(a=>a.key===key)) : '名单暂不可用'
            return <button key={key} type="button" aria-label={'移除导师 '+name} disabled={!available}
              onClick={()=>onChange({...value,advisors:value.advisors.filter(k=>k!==key)})}>
              <span>{name}</span><X size={16} aria-hidden="true"/>
            </button>
          })}
        </div>}
      </div>
    </div>
    {compute && <div className="student-storage">
      <label>
        <input type="checkbox" checked={value.exchange} aria-label="实验盘" onChange={e=>onChange({
          ...value, exchange:e.target.checked, projects:e.target.checked && value.projects,
        })}/>
        <span><strong>实验盘</strong><small>工作区与网盘共用“我的实验文件”</small></span>
        <span className="disk-capacity">10 GiB</span>
      </label>
      <label>
        <input type="checkbox" checked={value.projects} aria-label="网盘项目目录" onChange={e=>onChange({
          ...value, projects:e.target.checked, exchange:e.target.checked || value.exchange,
        })}/>
        <span><strong>网盘项目目录</strong><small>显示“我的项目”和只读的“训练结果”</small></span>
      </label>
    </div>}
  </fieldset>
}
