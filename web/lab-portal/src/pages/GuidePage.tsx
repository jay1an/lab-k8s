import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { ChevronDown, ClipboardCheck, Download, FileText, FolderOpen, Gpu, Package, Terminal } from 'lucide-react'
import type { LucideIcon } from 'lucide-react'
import { CopyButton } from '../components/CopyButton'
import { WorkspaceTransfer } from '../components/WorkspaceTransfer'
import { ResourceDownload } from '../components/ResourceDownload'
import { PageHeader } from '../components/ui'
import { useCloudLinks } from '../portal/useCloudLinks'
import { usePortal } from '../portal/PortalProvider'
import { awaitingFirstHome, cpuCreationBlocker } from '../lib/pool_access'
import { useStorageAccess } from '../portal/StorageAccess'
import { fitsPair } from '../lib/trainingOffer'
import { pairCounts, validProfile } from '../lib/trainingHardware'
import { useTrainingAccess } from '../portal/TrainingAccess'
import { linear as exampleScript } from '../examples'
import { DDPDownload } from '../components/TrainingHardware'
import './overview.css'
import './guide.css'

function Question({ title, icon:Icon, children, initial=false, onToggle }: {
  title:string; icon:LucideIcon; children:React.ReactNode; initial?:boolean; onToggle?:(open:boolean) => void
}) {
  return <details open={initial} onToggle={event => onToggle?.(event.currentTarget.open)}>
    <summary><Icon />{title}<ChevronDown /></summary>
    <div className="help-body">{children}</div>
  </details>
}

function Example({command}:{command:string}) {
  return <div className="help-example"><code>{command}</code>
    <CopyButton label="复制命令" value={command} /></div>
}

// Only the bundled tutorial is downloadable. No project or account data is included.
const exampleUrl = 'data:text/plain;charset=utf-8,' + encodeURIComponent(exampleScript)

function TrainingGuide({ projectUrl }: { projectUrl?: string }) {
  const [workspace, setWorkspace] = useState(false)
  const fromCloud = !!projectUrl && !workspace
  return <>
    <p>用 PyTorch 拟合一条直线。示例会生成训练数据，日志里可以看到误差逐步下降。</p>
    <div className="help-example">
      <a className="btn btn-small btn-secondary" href={exampleUrl} download="train.py">
        <Download aria-hidden="true" />下载 train.py
      </a>
      <CopyButton label="复制代码" value={exampleScript} />
    </div>
    {projectUrl && <div className="help-method" role="group" aria-label="提交方式">
      <button type="button" aria-pressed={fromCloud} onClick={() => setWorkspace(false)}>从网盘提交</button>
      <button type="button" aria-pressed={!fromCloud} onClick={() => setWorkspace(true)}>从工作区提交</button>
    </div>}
    {fromCloud ? <ol>
      <li>在<a href={projectUrl} target="_blank" rel="noopener noreferrer">我的项目</a>新建文件夹，上传 <code>train.py</code>。</li>
      <li>打开<Link to="/training/new">新建 GPU 任务</Link>，点“从网盘选”，选择这个文件夹。</li>
      <li>保留默认命令 <code>python train.py</code>，确认额度后提交。全程无需启动工作区。</li>
    </ol> : <>
      <p>把脚本保存为个人盘项目里的 <code>train.py</code>。在项目目录运行下面的命令，用终端返回的链接确认提交。</p>
      <Example command="lab train python train.py --epochs 20" />
      <p>旧工作区也可直接<Link to="/training/new">新建 GPU 任务</Link>。提交后可停 CPU 工作区。</p>
    </>}
    <p>任务结束会释放显卡。在<Link to="/training">GPU 任务</Link>里打开结果目录，模型保存在 <code>outputs/</code>。</p>
  </>
}

function PaperGuide({ primary = false }: { primary?: boolean }) {
  const cloud = useCloudLinks()
  return <>
    {cloud.review && <Question title="审核学生论文" icon={ClipboardCheck} initial={primary}>
      <p>打开<a href={cloud.review} target="_blank" rel="noopener noreferrer">待我审核</a>，核对论文、数据、代码和缺项说明。</p>
      <p>需补交时写明原因并退回。审核通过后材料只读，系统会自动归档。</p>
      <p>在<a href={cloud.students} target="_blank" rel="noopener noreferrer">我的学生</a>查看师生绑定。</p>
    </Question>}
    {cloud.mine && <Question title="提交论文材料" icon={FileText} initial={primary && !cloud.review}>
      <p>在<a href={cloud.mine} target="_blank" rel="noopener noreferrer">我的论文</a>新建论文，保存草稿后添加文件或从网盘导入。</p>
      <p>确认导师和材料后提交审核。导师作出决定前，可点“撤回并编辑”继续修改。</p>
    </Question>}
  </>
}

export function GuidePage() {
  const { me } = usePortal()
  const training = useTrainingAccess()
  const cloud = useCloudLinks(training.exchange)
  const { access } = useStorageAccess()
  const [search] = useSearchParams()
  const [showFiles, setShowFiles] = useState(false)
  const showTraining = training.enabled && search.get('topic') === 'training'
  const showDownload = search.get('topic') === 'download'
  if (!me) return null
  const groupSizes = pairCounts((training.profiles ?? []).filter(validProfile))
  if (awaitingFirstHome(me) || me.subject.status !== 'active') {
    return <div className="desk help">
      <PageHeader title="使用指南" actions={<Link className="btn btn-secondary" to="/">返回总览</Link>} />
      <section aria-label="常用操作" className="desk-panel">
        <PaperGuide primary />
        {cloud.files ? <Question title="查看个人文件" icon={FolderOpen} initial={!cloud.papers}>
          <p>在<a href={cloud.files} target="_blank" rel="noopener noreferrer">我的文件</a>上传和下载个人文档。{cloud.mine && "论文材料请在论文归档中另行提交。"}</p>
        </Question> : <p>网盘入口暂时关闭。</p>}
      </section>
    </div>
  }
  const canCreate = !cpuCreationBlocker(me, me.pools.find(pool => pool.id === 'cpu'))
  const tutorial = training.enabled && <Question title="让 GPU 在后台跑训练" icon={Gpu} initial={showTraining}>
    {training.linear && <Link className="btn btn-small btn-primary" to="/training/new?example=linear">直接试用示例</Link>}
    <TrainingGuide projectUrl={cloud.projects} />
  </Question>
  const download = <Question title="下载代码和模型" icon={Download} initial={showDownload}>
    <ResourceDownload />
  </Question>
  return <div className="desk help">
    <PageHeader title="使用指南" actions={canCreate && !showTraining &&
      <Link className="btn btn-primary" to="/workspaces/new?pool=cpu">创建工作区</Link>} />
    <section aria-label="常用操作" className="desk-panel">
      {showTraining && tutorial}
      {showDownload && download}
      <Question title="第一次使用工作区" icon={Terminal} initial={!showTraining && !showDownload}>
        <p>在实验室内网或 Tailscale 上，用同一个实验室账号登录门户、Coder 和网盘。</p>
        <ol>
          <li>确认<Link to="/storage">个人盘</Link>已就绪，选择 CPU 和基础环境，给工作区起个名字。</li>
          <li>在<Link to="/workspaces">我的工作区</Link>点“连接”，打开终端或当前环境提供的编辑器。</li>
          <li>保存文件后点“停止”。下次启动同一个工作区，就能继续使用个人盘里的文件。</li>
        </ol>
      </Question>
      <Question title="安装 Python 依赖" icon={Package}>
        <p>在工作区终端运行安装命令。例如安装指定版本的 boltons。</p>
        <Example command="pip install boltons==24.0.0" />
        <p>同一工作区使用相同基础镜像时，重启后仍可使用已装的包。换镜像前，把项目依赖写进 <code>requirements.txt</code>。</p>
        <p>需要更换 CUDA 或系统库时，可选用<Link to="/environments">其他基础环境</Link>，或<Link to="/environments/request">申请新环境</Link>。</p>
      </Question>
      {!showDownload && download}
      <Question title={cloud.projects || cloud.exchange ? '在网盘和工作区之间传文件' : '在电脑和工作区之间传文件'}
        icon={FolderOpen} onToggle={setShowFiles}>
        {showFiles && !cloud.projects && !cloud.exchange && <WorkspaceTransfer />}
        {cloud.projects ? <>
          <p><a href={cloud.projects} target="_blank" rel="noopener noreferrer">我的项目</a>对应工作区的 <code>~/projects</code>。在任一处更新代码，另一处刷新后就能看到。改名或删除请在工作区操作。</p>
          <p>任务结束后，在任务详情点“在网盘查看结果”即可下载模型。也可以按任务编号浏览
            <a href={cloud.results} target="_blank" rel="noopener noreferrer">训练结果</a>。</p>
        </> : null}
        {cloud.exchange && <p>把文件拖进网盘的
          <a href={cloud.exchange} target="_blank" rel="noopener noreferrer">我的实验文件</a>，
          在工作区打开 <code>/exchange</code>。在这个目录保存的文件也会出现在网盘。</p>}
      </Question>
      {cloud.datasets && cloud.models && <Question title="与全组共享数据集和模型" icon={FolderOpen}>
        <p>在<a href={cloud.datasets} target="_blank" rel="noopener noreferrer">公共数据集</a>或
          <a href={cloud.models} target="_blank" rel="noopener noreferrer">公共模型</a>中点“上传资料”。同名文件不会被覆盖。
          {access?.datasets && <>工作区可从 <code>/datasets</code> 读取数据集。</>}
          {access?.models && <>模型保存在 <code>/models</code>。</>}</p>
      </Question>}
      <PaperGuide />
      {!showTraining && tutorial}
      {training.enabled && training.launchers?.includes('torchrun') && <Question title="用两张显卡训练" icon={Gpu}>
        <p>把示例放进{cloud.projects ? <a href={cloud.projects} target="_blank" rel="noopener noreferrer">我的项目</a> : '个人盘'}的空文件夹，
          <Link to="/training/new">新建 GPU 任务</Link>时填入该文件夹路径。</p>
        <DDPDownload />
        <ol>
          <li>运行命令填 <code>train_ddp.py</code>，显卡数量选 2 张。</li>
          <li>启动方式选 torchrun。两张卡在同一台机器上，每张卡运行一个进程。</li>
          <li>日志出现两个进程后，检查误差是否下降。模型只由主进程写入 <code>outputs/</code>。</li>
        </ol>
        <p>自己的代码如果已经管理多张卡，选 Python。每张卡有独立的显存。</p>
      </Question>}
      {training.enabled && groupSizes.length > 0 && training.launchers?.includes('torchrun') && (
        <Question title="双机分布式训练" icon={Gpu}>
          <p>在<Link to="/training/new">新建 GPU 任务</Link>选择双机，共 {groupSizes.join(' 或 ')} 张卡。
            命令填 <code>python train.py</code> 和脚本参数，平台用 torchrun 启动进程。</p>
          <p>{fitsPair(me) ? '填写两台机器合计的 CPU 和内存。' : '双机训练至少需要 2 核 CPU 和 4 GiB 内存。'}
            每张卡保留一份模型。用 <code>LOCAL_RANK</code> 选卡，只让全局 <code>RANK=0</code> 保存共享结果。</p>
          <DDPDownload distributed />
        </Question>
      )}
      {training.enabled && <Question title="训练自己的项目" icon={FolderOpen}>
        <p>额外依赖写入 <code>requirements.txt</code>，提交时勾选安装依赖。请勿在命令中填写密码或密钥。</p>
        <p>数据在项目的 <code>data</code> 里时，选“项目内”并填 <code>data</code>。脚本可沿用原相对路径，数据只读且无需复制。</p>
        <p>需要逐行调试时可<Link to="/workspaces/new?pool=gpu-standard">创建 GPU 工作区</Link>。</p>
      </Question>}
    </section>
  </div>
}
