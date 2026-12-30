import { describe, expect, it } from 'vitest'
import cases from '../../../../services/lab-policy/internal/model/testdata/student_access_cases.json'
import published from '../../../../services/lab-policy/internal/model/student_access.json'
import { choiceLabel, planDefaults, readCatalog, type StudentCatalog } from '../api/studentCatalog'
import { activityLabel, emptyOptions, gpuLabel, readOptions, reducesGPU, type StudentOptions } from '../api/studentServices'

const advertised = published as StudentCatalog
const options = (input: object) => ({...emptyOptions(), ...input} as StudentOptions)

describe('Student access contract', () => {
  it.each(cases)('uses the shared choices for $name', current => {
    const next = options(current.input)
    if (!current.valid) {
      expect(() => readOptions(next)).toThrow()
      return
    }
    expect(readOptions(next)).toEqual(next)
    for (const previous of cases.filter(c => c.valid)) {
      expect(reducesGPU(options(previous.input), next), previous.name)
        .toBe(current.reduces?.includes(previous.name))
    }
  })

  it('uses server order, defaults, and preserves the selected storage and advisor', () => {
    const selected = { ...emptyOptions(), projects:true, advisors:['c'.repeat(64)] }
    const catalog = readCatalog(advertised)
    expect(planDefaults(catalog,'starter',selected)).toEqual({...selected,training:'single'})
    expect(planDefaults(catalog,'research',selected)).toEqual({...selected,gpus:1})
    const changed = structuredClone(catalog)
    changed.gpu_choices.reverse()
    changed.gpu_choices.find(c => c.training==='single')!.default_for = undefined
    changed.gpu_choices.find(c => c.training==='approval')!.default_for = 'starter'
    expect(planDefaults(readCatalog(changed),'starter',selected)).toEqual({...selected,training:'approval'})
    expect(choiceLabel(catalog.gpu_choices.find(c=>c.training==='single')!)).toBe('独立训练 · 1 张标准 GPU · 8 小时')
    expect(choiceLabel({gpus:2})).toBe('工作区与训练共用 2 张标准 GPU')
    expect(readCatalog(changed).gpu_choices).toEqual(changed.gpu_choices)
  })

  it('uses the same allowance label on account creation and on the active member', () => {
    for (const choice of advertised.gpu_choices) {
      const settings = readOptions(options(choice))
      expect(gpuLabel(settings)).toEqual(choiceLabel(choice))
    }
  })

  it('describes running reservations and job-only activity without guessing that an idle GPU is free', () => {
    const flags = { workspace:false, gpu_held:false }
    expect(activityLabel({ busy:false, activity:flags })).toBe('')
    expect(activityLabel({ busy:true })).toContain('尚未结束')
    expect(activityLabel({ busy:true, activity:{...flags, training:'queued'} })).toBe('训练排队中')
    expect(activityLabel({ busy:true, activity:{...flags, gpu_held:true} })).toBe('GPU 额度尚未释放')
    expect(activityLabel({ busy:true, activity:{workspace:true, gpu_held:true, training:'running'} }))
      .toBe('工作区占用中 · 训练运行中')
  })

  it('offers only the original options when there is no catalog', () => {
    const legacy = readCatalog()
    expect(legacy.gpu_choices).toEqual([{gpus:1},{gpus:2},{gpus:0}])
    expect(planDefaults(legacy,'starter',emptyOptions())).toEqual(emptyOptions())
  })

  it('rejects unknown, ambiguous or misrepresented choices', () => {
    for (const choice of [{gpus:3},{gpus:1},{gpus:2,training:'approval'},
      {gpus:0,training:'single',standard_cards:1,max_minutes:800}]) {
      expect(() => readCatalog({...advertised,gpu_choices:[...advertised.gpu_choices,
        choice as StudentCatalog['gpu_choices'][number]]})).toThrow()
    }
    expect(() => readCatalog({...advertised,gpu_choices:[]})).toThrow()
    expect(() => readCatalog({...advertised,max_advisors:999})).toThrow()
  })
})
