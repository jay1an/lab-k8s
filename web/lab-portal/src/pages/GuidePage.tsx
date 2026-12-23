import { Link, useSearchParams } from 'react-router-dom'
import { ChevronDown, Download, FolderOpen, Gpu, Package, Terminal } from 'lucide-react'
import type { LucideIcon } from 'lucide-react'
import { CopyButton } from '../components/CopyButton'
import { PageHeader } from '../components/ui'
import { cloudDriveConfig, cloudFilesUrl } from '../lib/cloudDrive'
import { useStorageAccess } from '../portal/StorageAccess'
import { useTrainingAccess } from '../portal/TrainingAccess'
import exampleScript from '../examples/train.py?raw'
import './overview.css'
import './guide.css'

function Question({ title, icon:Icon, children, initial=false }: {
  title:string; icon:LucideIcon; children:React.ReactNode; initial?:boolean
}) {
  return <details open={initial}>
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

function TrainingGuide({ exchangeUrl }: { exchangeUrl?: string }) {
  return <>
    <p>用 PyTorch 拟合一条直线。示例自带数据，跑完后能在日志里看到误差和模型文件的位置。</p>
    <div className="help-example">
      <a className="btn btn-small btn-secondary" href={exampleUrl} download="train.py">
        <Download aria-hidden="true" />下载 train.py
      </a>
      <CopyButton label="复制代码" value={exampleScript} />
    </div>
    {exchangeUrl && <p><strong>从网盘提交</strong>　在
      <a href={exchangeUrl} target="_blank" rel="noopener noreferrer">我的实验文件</a>
      新建文件夹，上传脚本。打开<Link to="/training/new">新建 GPU 任务</Link>，点“从网盘选”，选择这个文件夹。</p>}
    <p><strong>从工作区提交</strong>　把脚本保存为 <code>train.py</code>，在同一目录运行下面的命令，再打开终端给出的链接确认。</p>
    <Example command="lab train python train.py --epochs 20" />
    {!exchangeUrl && <p>也可以在<Link to="/training/new">新建 GPU 任务</Link>里指定个人盘的项目目录。</p>}
    <p>提交后可以停止 CPU 工作区。训练结束自动释放显卡，在<Link to="/training">GPU 任务</Link>查看日志和结果目录。需要逐行调试时可<Link to="/workspaces/new?pool=gpu-standard">创建 GPU 工作区</Link>。</p>
    <p>换成自己的项目时，额外依赖写入 <code>requirements.txt</code>。数据在项目的 <code>data</code> 里时，选“项目内”并填 <code>data</code>，脚本可沿用原相对路径。请勿在命令中填写密码或密钥。</p>
  </>
}

export function GuidePage() {
  const cloud = cloudDriveConfig()
  const { access } = useStorageAccess()
  const training = useTrainingAccess()
  const [search] = useSearchParams()
  const showTraining = training.enabled && search.get('topic') === 'training'
  const exchangeUrl = cloud.enabled && training.exchange && !!access?.exchange_bytes
    ? cloudFilesUrl(cloud, true) : undefined
  return <div className="desk help">
    <PageHeader title="使用指南" actions={<Link className="btn btn-primary" to="/workspaces/new?pool=cpu">创建工作区</Link>} />
    <section aria-label="常用操作" className="desk-panel">
      <Question title="第一次使用工作区" icon={Terminal} initial={!showTraining}>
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
      <Question title="在网盘和工作区之间传文件" icon={FolderOpen}>
        <p>代码、训练输出和依赖保存在工作区个人盘 <code>~</code> 下。
          {cloud.enabled && <>网盘的<a href={cloudFilesUrl(cloud)} target="_blank" rel="noopener noreferrer">我的文件</a>是独立的个人空间。</>}</p>
        {cloud.enabled && !!access?.exchange_bytes && <p>把文件拖进网盘的
          <a href={cloudFilesUrl(cloud,true)} target="_blank" rel="noopener noreferrer">我的实验文件</a>，
          在工作区打开 <code>/exchange</code>。在这个目录保存的文件也会出现在网盘。</p>}
        {cloud.enabled && cloud.libraryEnabled && <p>要给全组共享数据集或模型，在对应页面点“上传资料”。同名文件不会被覆盖。
          {access?.datasets && <>工作区可从 <code>/datasets</code> 读取数据集。</>}
          {access?.models && <>模型保存在 <code>/models</code>。</>}</p>}
      </Question>
      {training.enabled && <Question title="让 GPU 在后台跑训练" icon={Gpu} initial={showTraining}>
        <TrainingGuide exchangeUrl={exchangeUrl} />
      </Question>}
    </section>
  </div>
}
