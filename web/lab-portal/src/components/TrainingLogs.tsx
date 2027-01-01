import { useEffect, useRef, useState } from 'react'
import { isRunningJob, type TrainingJob } from '../api/training'
import { CopyButton } from './CopyButton'

// The peer network uses only numeric Pod addresses. PyTorch can repeat
// this exact reverse lookup notice for every rank. Keep the raw log intact.
const lookupNotice = /^\[W\d{3,4} [\d:.]+ socket\.cpp:\d+\] \[c10d\] The hostname of the client socket cannot be retrieved\. err=-3\r?$/

function displayedLog(raw: string, paired: boolean) {
  if (!paired) return { text: raw, notices: 0 }
  const lines = raw.split('\n')
  const visible = lines.filter(line => !lookupNotice.test(line))
  const notices = lines.length - visible.length
  return notices > 1 && visible.some(line => line.trim())
    ? { text: visible.join('\n'), notices }
    : { text: raw, notices: 0 }
}

export function TrainingLogs({ job }: { job: TrainingJob }) {
  const box = useRef<HTMLPreElement>(null)
  const follow = useRef(true)
  const [selected, setSelected] = useState('')
  const [expanded, setExpanded] = useState(false)
  const hosts = job.node_logs
  const streams = hosts?.length === 2 && hosts[0].node === job.placement?.node &&
    hosts[1].node === job.placement?.peer?.node ? hosts : []
  const active = streams.find(stream => stream.node === selected)
  const raw = (active ? active.log_tail : job.log_tail) || ''
  const { text, notices } = displayedLog(raw, job.spec.node_count === 2)
  const visible = expanded ? raw : text
  useEffect(() => {
    if (box.current && follow.current) box.current.scrollTop = box.current.scrollHeight
  }, [visible, selected])
  function choose(host: string) {
    follow.current = true
    setSelected(host)
  }
  return (
    <section className="task-log" aria-label="运行日志">
      <div>
        <h2>运行日志</h2>
        {streams.length > 0 && <div role="group" aria-label="日志节点" className="task-log-hosts">
          <button type="button" aria-pressed={!active} onClick={() => choose('')}>全部</button>
          {streams.map(({ node }) => (
            <button type="button" key={node} aria-pressed={active?.node === node}
              onClick={() => choose(node)}>{node}</button>
          ))}
        </div>}
        {raw && <CopyButton value={raw} label="复制日志" />}
      </div>
      <pre
        tabIndex={0}
        ref={box}
        onScroll={(e) => {
          const el = e.currentTarget
          follow.current = el.scrollHeight - el.scrollTop - el.clientHeight < 24
        }}
      >
        {visible || (isRunningJob(job) ? '等待输出…' : '本次任务没有可显示的输出。')}
      </pre>
      {!!notices && <button type="button" className="task-log-notices" aria-expanded={expanded}
        onClick={() => setExpanded(!expanded)}>
        {expanded ? '收起' : '展开'} {notices} 条重复的主机名查询提示
      </button>}
    </section>
  )
}
