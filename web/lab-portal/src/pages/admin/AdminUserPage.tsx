import { homeTargetReached, homeUsage } from '../../lib/homeDisk'
import { useEffect, useState, type ReactNode } from 'react'
import { Link, useParams } from 'react-router-dom'
import { ChevronLeft, RefreshCw } from 'lucide-react'
import { useAsync } from '../../hooks/useAsync'
import { usePortal } from '../../portal/PortalProvider'
import { HomeCard } from '../../components/HomeCard'
import { CopyButton } from '../../components/CopyButton'
import { Alert, ErrorState, Pill, Skeleton } from '../../components/ui'
import { formatCpu, formatBytes, formatLimit, tierLabel } from '../../lib/format'
import type { AdminUser } from '../../api/types'
import { copy } from '../../i18n/zh'
import { refreshPortalData } from '../../lib/refresh'
import { StudentSetupPanel } from './StudentSetupPanel'
import { MemberSettingsForm } from './MemberSettingsForm'
import { StudentServices } from './StudentServices'
import { MemberDialog, roles } from './MemberDialog'
import { MemberNameButton, MemberNameDialog } from './MemberName'
import { useMembers } from './useMembers'
import '../overview.css'
import '../setup.css'
import './admin.css'

const labels = copy.admin

export function AdminUserPage() {
  const { userId = '' } = useParams<{ userId: string }>()
  const { me } = usePortal()
  return <Member key={JSON.stringify([me?.subject.coder_user_id, userId])} userId={userId} />
}

function Member({ userId }: { userId: string }) {
  const { api } = usePortal()
  const state = useAsync(async () => {
    const item = await api.adminGetUser(userId)
    if (item.subject.coder_user_id !== userId) throw new Error('加载成员失败')
    return item
  }, [api, userId])
  const [update, setUpdate] = useState<{ source: AdminUser; response: AdminUser }>()
  // Display the confirmed server response while the subsequent GET is in flight.
  const user = update && state.data === update.source ? update.response : state.data
  const { reload } = state
  const members = useMembers(reload)
  const account = members.data?.items.find(
    (item) => item.stage === 'linked' && item.coder_user_id === userId && item.username === user?.subject.username,
  )
  const role = user?.subject.academic_role
  const services = members.data?.services
  const student = services?.students.find(
    (plan) => plan.coder_user_id === userId && plan.id === account?.request_id,
  )
  const closing = !!student?.retirement
  const graduated = student?.stage === 'graduated'
  const showSettings = !closing && !members.initial && !members.error
  const editable =
    account && !closing && !user?.subject.is_admin && user?.subject.status === 'active' ? account : null
  const firstDisk =
    user?.subject.status === 'active' &&
    !user.subject.is_admin &&
    user.subject.tier === 'basic' &&
    (user.home.status === 'NOT_CONFIGURED' ||
      (user.home.status === 'PROVISIONING' && user.home.quota.hard_limit_bytes == null))

  useEffect(() => {
    if (user?.home.status !== 'PROVISIONING') return
    let ticks = 0
    const timer = setInterval(() => (++ticks > 60 ? clearInterval(timer) : reload()), 5000)
    return () => clearInterval(timer)
  }, [user?.home.status, reload])

  return (
    <div className="desk manage member-edit">
      <div className="member-nav">
        <Link className="setup-back" to="/admin/users">
          <ChevronLeft />
          {labels.usersTitle}
        </Link>
        <button
          className="btn btn-ghost icon-button"
          disabled={state.loading}
          onClick={members.refresh}
          aria-label="刷新成员"
        >
          <RefreshCw />
        </button>
      </div>
      {members.dialogProps && <MemberDialog {...members.dialogProps} />}
      {members.nameProps && <MemberNameDialog {...members.nameProps} />}
      {members.notice && <Alert tone="success">{members.notice}</Alert>}
      {members.error ? (
        <Alert
          tone="warning"
          action={
            <button className="btn btn-ghost" onClick={members.refresh}>
              重试
            </button>
          }
        >
          账号信息暂时不可用
        </Alert>
      ) : null}
      {!user && state.loading && <Skeleton lines={6} />}
      {state.error ? <ErrorState error={state.error} onRetry={reload} /> : null}
      {user && (
        <>
          <header className="member-title">
            <div className="member-name">
              <h1>{user.subject.display_name?.trim() || user.subject.username}</h1>
              {editable && <MemberNameButton member={editable} open={members.editName} disabled={!!state.error} />}
            </div>
            <Pill
              tone={
                graduated
                  ? 'neutral'
                  : closing
                    ? 'warning'
                    : user.subject.status === 'active'
                      ? 'success'
                      : 'danger'
              }
            >
              {graduated
                ? '已毕业'
                : closing
                  ? '停用中'
                  : user.subject.status === 'active'
                    ? labels.active
                    : labels.suspended}
            </Pill>
            {editable && (
              <button
                type="button"
                className="btn btn-secondary btn-small member-reset"
                disabled={!!state.error}
                onClick={() => members.open(editable)}
              >
                重置密码
              </button>
            )}
          </header>
          <details className="member-id">
            <summary>
              @{user.subject.username}
              {role && ' · ' + roles[role]}
              {!closing && ' · ' + tierLabel(user.subject.tier)}
            </summary>
            <code>{userId}</code>
            <CopyButton value={userId} />
          </details>
          {members.initial && <Skeleton lines={3} />}
          {student && services && (
            <StudentServices
              key={user.subject.status}
              plan={student}
              services={services}
              refresh={members.refresh}
              disabled={!!state.error}
              paused={user.subject.status === 'suspended'}
            />
          )}
          {showSettings && firstDisk && role !== 'teacher' && (
            <StudentSetupPanel key={user.subject.username} user={user} unavailable={!!state.error} />
          )}
          {showSettings && (
            <MemberDetails compact={firstDisk}>
              <MemberSettingsForm
                user={user}
                student={student}
                unavailable={!!state.error}
                refresh={members.refresh}
                refreshing={state.loading}
                onSaved={(response) => {
                  if (state.data) setUpdate({ source: state.data, response })
                }}
              />
              <div className="desk-col">
                <section className="desk-panel">
                  <header>
                    <h2>{labels.currentUse}</h2>
                  </header>
                  <dl className="member-usage">
                    <div>
                      <dt>CPU</dt>
                      <dd>{formatCpu(user.usage.cpu_millicores)}</dd>
                    </div>
                    <div>
                      <dt>内存</dt>
                      <dd>{formatBytes(user.usage.memory_bytes)}</dd>
                    </div>
                    <div>
                      <dt>标准 GPU</dt>
                      <dd>{user.usage.gpu_standard ?? '未知'}</dd>
                    </div>
                    <div>
                      <dt>高级 GPU</dt>
                      <dd>{user.usage.gpu_premium ?? '未知'}</dd>
                    </div>
                    <div>
                      <dt>工作区</dt>
                      <dd>{user.usage.workspaces ?? '未知'}</dd>
                    </div>
                  </dl>
                </section>
                {user.home.status !== 'NOT_CONFIGURED' && <HomeSection user={user} unavailable={!!state.error} />}
              </div>
            </MemberDetails>
          )}
        </>
      )}
    </div>
  )
}

function MemberDetails({ compact, children }: { compact: boolean; children: ReactNode }) {
  // When the first volume becomes ready, keep the editor mounted so a
  // background refresh cannot discard an unfinished change.
  return (
    <details className="student-manual" open={compact ? undefined : true}>
      <summary hidden={!compact}>账号与额度设置</summary>
      <div className="member-body">{children}</div>
    </details>
  )
}

function HomeSection({ user, unavailable }: { user: AdminUser; unavailable: boolean }) {
  const { api } = usePortal()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>(null)
  const home = user.home
  const actual = home.quota.hard_limit_bytes
  const ready = homeTargetReached(home, user.limits.home_bytes)
  const sample = homeUsage(home.disk_usage, home.quota)
  const provision = async () => {
    if (busy || unavailable) return
    setBusy(true)
    setError(null)
    try {
      await api.adminProvisionHome(user.subject.coder_user_id, null, crypto.randomUUID())
      refreshPortalData()
    } catch (failure) {
      setError(failure)
    } finally {
      setBusy(false)
    }
  }

  const info = (
    <HomeCard
      home={home}
      limitBytes={user.limits.home_bytes}
      isAdmin
      embedded
      onProvision={home.status === 'FAILED' && user.subject.status === 'active' ? provision : undefined}
      busy={busy || unavailable}
    />
  )
  return (
    <section className="desk-panel member-disk-state">
      <header>
        <h2>{labels.storageTitle}</h2>
        {ready && <Pill tone="success">已就绪</Pill>}
      </header>
      {error ? <ErrorState error={error} compact /> : null}
      {ready ? (
        <>
          <dl className="member-usage">
            <div>
              <dt>实际容量</dt>
              <dd>{formatLimit(actual)}</dd>
            </div>
            <div>
              <dt>已用</dt>
              <dd>
                {sample ? (sample.status === 'fresh' ? '' : '上次 ') + formatBytes(sample.used) : '暂无最新读数'}
              </dd>
            </div>
          </dl>
          <details>
            <summary>存储详情</summary>
            {info}
          </details>
        </>
      ) : (
        info
      )}
      {home.provision_task_id && home.status !== 'PROVISIONING' && (
        <details>
          <summary>历史配置任务</summary>
          <code>{home.provision_task_id}</code>
        </details>
      )}
    </section>
  )
}
