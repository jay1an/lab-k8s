import { useState } from "react";
import { Alert, EmptyState, ErrorState, PageHeader, Section, Skeleton } from "../../components/ui";
import { useAsync } from "../../hooks/useAsync";
import { environmentsApi } from "../../api/environments";
import type { ImageRequest } from "../../api/environments";
import { copy } from "../../i18n/zh";
import { usePortal } from "../../portal/PortalProvider";


export function AdminImageRequestsPage() {
  const { env } = usePortal();
  const state = useAsync(() => env.mode === 'fixture' ? Promise.resolve({ items: [] }) : environmentsApi.adminListImageRequests(), [env.mode]);
  const [error, setError] = useState<unknown>(null);
  const act = async (fn: () => Promise<ImageRequest>) => {
    setError(null);
    try { await fn(); state.reload(); } catch (reason) { setError(reason); }
  };
  return (
    <>
      <PageHeader title={copy.environments.adminTitle} description={copy.environments.adminDesc} />
      <Alert tone="info" title={copy.environments.manualNote}>{copy.environments.pendingBody}</Alert>
      {error ? <ErrorState error={error} compact /> : null}
      <Section title={copy.environments.adminListTitle} description={copy.environments.adminListDesc}>
        {state.loading ? <Skeleton lines={4} /> : null}
        {state.error ? <ErrorState error={state.error} onRetry={state.reload} /> : null}
        {state.data?.items.length === 0 ? <EmptyState title={copy.environments.adminEmpty} hint={copy.environments.adminEmptyHint} /> : null}
        {state.data?.items.map((request) => (
          <article className="node-card" key={request.request_id}>
            <header className="node-head"><div><h3>{request.purpose}</h3><p className="muted small">{request.status} · {request.base_environment || "—"}</p></div></header>
            <p className="muted small">{request.packages.map((pkg) => `${pkg.name} ${pkg.version ?? ""}`).join(" · ")}</p>
            <div className="form-actions">
              {request.status === "pending" || request.status === "reviewing" ? (
                <>
                  <button type="button" className="btn btn-small btn-primary" onClick={() => act(() => environmentsApi.adminReview(request.request_id, "approve", "approved for manual build", crypto.randomUUID()))}>同意</button>
                  <button type="button" className="btn btn-small btn-secondary" onClick={() => act(() => environmentsApi.adminReview(request.request_id, "reject", "rejected by admin", crypto.randomUUID()))}>拒绝</button>
                </>
              ) : null}
              {request.status === "approved" ? <button type="button" className="btn btn-small" onClick={() => act(() => environmentsApi.adminProgress(request.request_id, "building", "manual build started", null, crypto.randomUUID()))}>开始构建</button> : null}
              {request.status === "building" ? <button type="button" className="btn btn-small" onClick={() => act(() => environmentsApi.adminProgress(request.request_id, "testing", "manual testing", null, crypto.randomUUID()))}>开始测试</button> : null}
              {request.status === "testing" ? <span className="muted small">available 需关联已发布版本，请在版本发布后操作</span> : null}
            </div>
          </article>
        ))}
      </Section>
    </>
  );
}
