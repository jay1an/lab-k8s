import { useState } from "react";
import { Alert, EmptyState, ErrorState, PageHeader, Section, Skeleton } from "../../components/ui";
import { useAsync } from "../../hooks/useAsync";
import { r15Client } from "../../api/r15-adapter";
import type { Environment, ImageRequest } from "../../api/environments";
import { copy } from "../../i18n/zh";
import { usePortal } from "../../portal/PortalProvider";

export function AdminImageRequestsPage() {
  const { api, env } = usePortal();
  const client = r15Client(api);
  const state = useAsync(() => env.mode === "fixture" ? Promise.resolve({ items: [] }) : client.adminListImageRequests(), [env.mode]);
  const catalog = useAsync(() => env.mode === "fixture" ? Promise.resolve({ items: [] }) : client.adminListEnvironments(), [env.mode]);
  const [reasons, setReasons] = useState<Record<string, string>>({});
  const [deliveries, setDeliveries] = useState<Record<string, string>>({});
  const [error, setError] = useState<unknown>(null);
  const reason = (id: string) => reasons[id]?.trim() ?? "";
  const versions = (catalog.data?.items ?? []).flatMap((environment: Environment) =>
    environment.versions.filter((version) => version.status === "published").map((version) => ({ environment, version })),
  );
  const act = async (requestId: string, fn: () => Promise<ImageRequest>) => {
    if (!reason(requestId)) {
      setError(new Error(copy.environments.reasonRequired));
      return;
    }
    setError(null);
    try { await fn(); state.reload(); } catch (failure) { setError(failure); }
  };
  return (
    <>
      <PageHeader title={copy.environments.adminTitle} description={copy.environments.adminDesc} />
      <Alert tone="info" title={copy.environments.manualNote}>{copy.environments.manualProcess}</Alert>
      {error instanceof Error ? <p className="field-error" role="alert">{error.message}</p> : error ? <ErrorState error={error} compact /> : null}
      <Section title={copy.environments.adminListTitle} description={copy.environments.adminListDesc}>
        {state.loading ? <Skeleton lines={4} /> : null}
        {state.error ? <ErrorState error={state.error} onRetry={state.reload} /> : null}
        {state.data?.items.length === 0 ? <EmptyState title={copy.environments.adminEmpty} hint={copy.environments.adminEmptyHint} /> : null}
        {state.data?.items.map((request) => (
          <article className="node-card" key={request.request_id}>
            <header className="node-head"><div><h3>{request.purpose}</h3><p className="muted small">{request.status} · {request.base_environment || "—"}</p></div></header>
            <p className="muted small">{request.packages.map((pkg) => `${pkg.name} ${pkg.version ?? ""}`).join(" · ")}</p>
            <label className="field">
              <span className="field-label">{copy.environments.reviewReason} *</span>
              <input value={reasons[request.request_id] ?? ""} onChange={(event) => setReasons((prev) => ({ ...prev, [request.request_id]: event.target.value }))} maxLength={2000} />
            </label>
            <div className="form-actions">
              {request.status === "pending" || request.status === "reviewing" ? (
                <>
                  <button type="button" className="btn btn-small btn-primary" onClick={() => act(request.request_id, () => client.adminReview(request.request_id, "approve", reason(request.request_id), crypto.randomUUID()))}>{copy.environments.approve}</button>
                  <button type="button" className="btn btn-small btn-secondary" onClick={() => act(request.request_id, () => client.adminReview(request.request_id, "reject", reason(request.request_id), crypto.randomUUID()))}>{copy.environments.reject}</button>
                </>
              ) : null}
              {request.status === "approved" ? <button type="button" className="btn btn-small" onClick={() => act(request.request_id, () => client.adminProgress(request.request_id, "building", reason(request.request_id), null, crypto.randomUUID()))}>{copy.environments.startBuild}</button> : null}
              {request.status === "building" ? <button type="button" className="btn btn-small" onClick={() => act(request.request_id, () => client.adminProgress(request.request_id, "testing", reason(request.request_id), null, crypto.randomUUID()))}>{copy.environments.startTest}</button> : null}
              {request.status === "testing" ? (
                <>
                  <select value={deliveries[request.request_id] ?? ""} onChange={(event) => setDeliveries((prev) => ({ ...prev, [request.request_id]: event.target.value }))}>
                    <option value="">{copy.environments.selectVersion}</option>
                    {versions.filter(({ environment }) => environment.environment_id === request.base_environment).map(({ environment, version }) => (
                      <option key={version.version_id} value={version.version_id}>{environment.name} / {version.version_label}</option>
                    ))}
                  </select>
                  <button type="button" className="btn btn-small btn-primary" disabled={!deliveries[request.request_id]} onClick={() => act(request.request_id, () => client.adminProgress(request.request_id, "available", reason(request.request_id), deliveries[request.request_id], crypto.randomUUID()))}>{copy.environments.markAvailable}</button>
                </>
              ) : null}
              {request.status === "testing" && versions.length === 0 ? <span className="muted small">{copy.environments.noPublishedVersions}</span> : null}
            </div>
          </article>
        ))}
      </Section>
    </>
  );
}
