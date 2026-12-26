import { X } from 'lucide-react'
import type { Services, StudentOptions, Advisor } from '../../api/studentServices'
import { chooseGPU, choiceLabel, key } from '../../api/studentCatalog'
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
  const { advisors, advisors_available: available, catalog } = services
  const remaining = advisors.filter(a=>!value.advisors.includes(a.key))
  const add = value.advisors.length > 0
  return <fieldset className="student-fields" aria-label="学生权限" disabled={disabled}>
    <div className="student-controls">
      {compute && <Field label="GPU 权限">
        <select value={key(value)} onChange={event=>{
          const choice = catalog.gpu_choices.find(c => key(c) === event.target.value)
          if (choice) onChange(chooseGPU(choice, value))
        }}>
          {!catalog.gpu_choices.some(c => key(c) === key(value)) &&
            <option value={key(value)} disabled>原权限已下线</option>}
          {catalog.gpu_choices.map(c => <option key={key(c)} value={key(c)}>{choiceLabel(c)}</option>)}
        </select>
      </Field>}
      <div className="student-advisor">
        <Field label="指导老师">
          <select value="" disabled={!available || !remaining.length || value.advisors.length >= catalog.max_advisors}
            onChange={event=>{if (event.target.value) onChange({...value,advisors:[...value.advisors,event.target.value]})}}>
            <option value="">{!available ? '名单暂不可用' : !advisors.length ? '暂无可选老师'
              : !add ? '暂不绑定' : !remaining.length || value.advisors.length >= catalog.max_advisors ? '已选择' : '添加共同导师'}</option>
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
          ...value, exchange:e.target.checked,
        })}/>
        <span><strong>实验盘</strong><small>另开 10 GiB，工作区和网盘共用</small></span>
        <span className="disk-capacity">10 GiB</span>
      </label>
      <label>
        <input type="checkbox" checked={value.projects} aria-label="网盘项目目录" onChange={e=>onChange({
          ...value, projects:e.target.checked,
        })}/>
        <span><strong>网盘项目目录</strong><small>使用个人盘，显示“我的项目”和只读的“训练结果”</small></span>
      </label>
    </div>}
  </fieldset>
}
