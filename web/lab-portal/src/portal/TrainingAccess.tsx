import { createContext, useContext } from 'react'
import type { ReactNode } from 'react'
import { usePortal } from './PortalProvider'
import { TrainingProgress } from './TrainingProgress'
import { TaskDraft } from './TaskDraft'
import { useAsync } from '../hooks/useAsync'
import { validProfile } from '../lib/trainingHardware'
import type { TrainingCapabilities } from '../api/training'

interface Access {
  enabled: boolean
  resume: boolean
  linear: boolean
  exchange: boolean
  profiles?: TrainingCapabilities['profiles']
  launchers?: TrainingCapabilities['launchers']
  pending: boolean
  error: unknown
  retry: () => void
}

const TrainingContext = createContext<Access>({ enabled: false, resume: false, linear: false, exchange: false, pending: false, error: null, retry() {} })

export function TrainingAccess({ children }: { children: ReactNode }) {
  const { api, me } = usePortal()
  return <OwnerAccess key={me?.subject.coder_user_id} available={!!(me && me.subject.status === 'active' &&
    api.trainingCapabilities && api.listTrainingJobs && api.getTrainingJob && api.submitTraining && api.cancelTraining)}>
    {children}
  </OwnerAccess>
}

function OwnerAccess({ available, children }: { available: boolean; children: ReactNode }) {
  const { api } = usePortal()
  const caps = useAsync<TrainingCapabilities | null>(() => available ? api.trainingCapabilities!() : Promise.resolve(null), [available, api])
  const config = caps.data
  const supported = config?.profiles === undefined ? config?.gpu_type === 'tesla-t4-16gb' :
    Array.isArray(config.profiles) && config.profiles.some(validProfile)
  const enabled = !!(available && config?.enabled === true && supported && config.gpu_count === 1 &&
    config.max_active === 1 && config.max_minutes === 1440)
  return <TrainingContext.Provider value={{ enabled, exchange: enabled && caps.data?.exchange === true,
    resume: enabled && config?.resume === true,
    linear: enabled && Array.isArray(config?.profiles) && Array.isArray(config?.examples) && config.examples.includes('linear'),
    profiles: enabled ? caps.data?.profiles : undefined,
    launchers: enabled ? caps.data?.launchers : undefined,
    pending: available && !caps.data && caps.loading, error: caps.error, retry: caps.reload }}>
    <TaskDraft enabled={enabled}>
      <TrainingProgress enabled={enabled}>{children}</TrainingProgress>
    </TaskDraft>
  </TrainingContext.Provider>
}

export function useTrainingAccess() {
  return useContext(TrainingContext)
}
