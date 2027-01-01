import { duration, TrainingStatus } from '../components/TrainingStatus'
import { ChevronRight } from 'lucide-react'
import { Link } from 'react-router-dom'
import { canContinue, resumeLink } from '../lib/trainingResume'
import { useTrainingAccess } from '../portal/TrainingAccess'
import { canOrganizeOutput, hasFinishedFiles } from '../api/training'
import { ResultShortcut } from '../components/TrainingOutput'
import type { TaskMatch } from '../hooks/useTaskSearch'
import { formatDateTime } from '../lib/format'

// Keep the matching fragment in view on narrow screens. Let long paths
// lose the leading folders first, preserving their distinguishing leaf.
function ProjectPath({ text }: { text: string }) {
  const split = text.lastIndexOf('/')
  if (split <= 0) return <>{text}</>
  return (
    <span className="task-project">
      <span>{text.slice(0, split)}</span>
      <span>{text.slice(split)}</span>
    </span>
  )
}

function MatchedText({ text, query, path = false }: { text: string; query: string; path?: boolean }) {
  const start = query ? text.toLocaleLowerCase().indexOf(query) : -1
  if (start < 0) return path ? <ProjectPath text={text} /> : <>{text}</>
  const end = start + query.length
  return (
    <span className="task-match">
      <span className="task-path">
        <bdi dir="ltr">{text.slice(0, start)}</bdi>
      </span>
      <mark>{text.slice(start, end)}</mark>
      <span>{text.slice(end)}</span>
    </span>
  )
}

export function TrainingRow({
  record,
  query,
  showOutput,
  remember,
}: {
  record: TaskMatch
  query: string
  showOutput: boolean
  remember: (row: HTMLAnchorElement) => void
}) {
  const { job, project, command, hardware } = record
  const { resume } = useTrainingAccess()
  return (
    <div className="task-line">
      <Link
        className="task-entry"
        to={'/training/' + job.id}
        id={'task-' + job.id}
        onClick={(event) => {
          if (!event.ctrlKey && !event.metaKey && !event.shiftKey && !event.altKey)
            remember(event.currentTarget)
        }}
      >
        <span className="task-file">
          <strong title={project}>
            {job.spec.resume && <small className="task-resumed">续训</small>}
            <MatchedText text={project} query={query} path />
          </strong>
          <span title={command}>
            <MatchedText text={command} query={query} />
          </span>
        </span>
        <span className="task-state">
          <TrainingStatus job={job} />
          <small>
            <MatchedText text={hardware} query={query} />
          </small>
        </span>
        <span className="task-stamp">
          <time dateTime={job.created_at}>{formatDateTime(job.created_at)}</time>
          <span className="task-time">{duration(job)}</span>
        </span>
        <ChevronRight className="task-arrow" aria-hidden="true" />
      </Link>
      {showOutput && hasFinishedFiles(job) && (
        <div className="task-file-links">
          {resume && canContinue(job) && (
            <Link className="btn btn-small btn-ghost task-resume-link" to={resumeLink(job.id)}
              aria-label={'继续训练 · ' + job.spec.script + ' · ' + formatDateTime(job.created_at)}>继续训练</Link>
          )}
          <ResultShortcut job={job} />
          {canOrganizeOutput(job) && <Link id={'organize-' + job.id} to={'/training/' + job.id + '#files'}
            className="btn btn-small btn-ghost task-organize-link"
            aria-label={'整理文件 · ' + formatDateTime(job.created_at)}
            onClick={event => {
              if (!event.ctrlKey && !event.metaKey && !event.shiftKey && !event.altKey)
                remember(event.currentTarget)
            }}>整理文件</Link>}
        </div>
      )}
    </div>
  )
}
