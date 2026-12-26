import { Download, Gpu } from 'lucide-react'
import { Link } from 'react-router-dom'
import { ddp, linear } from '../examples'
import { availability } from '../lib/trainingHardware'
import type { hardwareSelection } from '../lib/trainingHardware'

type Selection = ReturnType<typeof hardwareSelection>

interface Props {
  cards: 1 | 2
  selection: Selection
  pending: boolean
  change: (count: 1 | 2) => void
}

export function TrainingExample({ cards, selection, pending, change }: Props) {
  const dual = cards === 2
  const script = dual ? 'train_ddp.py' : 'train.py'
  const url = 'data:text/plain;charset=utf-8,' + encodeURIComponent(dual ? ddp : linear)
  return <div className="training-example">
    <div className="task-count">
      <div role="group" aria-label="示例训练方式">
        <button type="button" disabled={pending} aria-pressed={!dual} onClick={() => change(1)}>单卡</button>
        {((selection.ddp && selection.maxCards >= 2) || dual) &&
          <button type="button" disabled={pending} aria-pressed={dual} onClick={() => change(2)}>双卡 DDP</button>}
      </div>
    </div>
    <div>
      <h3>用 PyTorch 拟合一条直线</h3>
      <p>脚本自动生成数据。可以在日志里看误差逐步下降，训练结束后下载模型权重。</p>
    </div>
    <div className="task-env-line">
      <code>{dual ? 'torchrun --nproc-per-node=2' : 'python'} {script}</code>
      <a className="task-ddp-download" download={script} href={url}><Download aria-hidden />下载代码</a>
    </div>
  </div>
}

export function ExampleResources({ selection, stale }: { selection: Selection; stale: boolean }) {
  const { sample, count, compatible } = selection
  return <div className="task-environment">
    <div className="task-env-line">
      <strong><Gpu aria-hidden />{count} 张 {compatible.length === 1 ? sample?.product : 'GPU'}</strong>
      <span>{stale ? '余量待更新' : availability(compatible, count)}</span>
    </div>
    {sample && <div className="task-env-line">
      <span>PyTorch {sample.pytorch.split('+')[0]} · CUDA {sample.cuda}</span>
      <Link to="/resources" target="_blank" rel="noopener noreferrer">查看节点</Link>
    </div>}
    <div className="task-env-line"><span>1 核 CPU · 2 GiB 内存</span><span>最长 5 分钟</span></div>
  </div>
}
