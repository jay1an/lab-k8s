import { createContext, useContext, useState, type ReactNode } from 'react'
import type { WorkspaceImage } from '../api/environments'
import { installCommand, projectRequirements } from '../lib/projectRequirements'
import { environmentLaunch } from '../lib/workspace_catalog'
import { CopyButton } from '../components/CopyButton'

interface Plan {
  image: string
  requirements: string
  workspace?: string
}

interface Installation {
  plan?: Plan
  change: (plan?: Plan) => void
}

const Context = createContext<Installation | null>(null)

// Keep one set of validated package names in the current account's tab.
// Neither commands nor the imported file go into routes, Coder or storage.
export function ProjectInstallScope({ children }: { children: ReactNode }) {
  const [plan, change] = useState<Plan>()
  return <Context.Provider value={{ plan, change }}>{children}</Context.Provider>
}

export function useProjectInstall(image?: WorkspaceImage) {
  const context = useContext(Context)
  const launch = image && environmentLaunch(image)
  const plan = context?.plan
  const draft = plan && !plan.workspace && plan.image === launch ? plan : null
  return {
    requirements: draft?.requirements ?? '',
    prepare(text: string) {
      const { lines, error } = projectRequirements(text)
      if (!launch || error) return
      if (lines.length) context?.change({ image: launch, requirements: lines.join('\n') })
      else if (draft) context?.change()
    },
    created(id: string) {
      if (draft && id) context?.change({ ...draft, workspace: id })
    },
  }
}

export function InstallNotice({ image, workspace }: { image?: WorkspaceImage; workspace?: string }) {
  const context = useContext(Context)
  const plan = context?.plan
  if (!plan || workspace !== plan.workspace) return null
  if (!workspace && (!image || plan.image !== environmentLaunch(image))) return null
  const parsed = projectRequirements(plan.requirements)
  if (!parsed.lines.length) return null
  const command = installCommand(parsed)
  return <section className="env-install" aria-label="项目依赖">
    <div>
      <strong>{workspace ? '在这个工作区的终端运行' : '创建后在工作区终端安装'}</strong>
      <CopyButton label="复制安装命令" value={command} />
      <button className="btn btn-ghost btn-small" type="button" onClick={() => context.change()}>
        {workspace ? '收起提示' : '移除清单'}
      </button>
    </div>
    <code className="env-command">{command}</code>
  </section>
}
