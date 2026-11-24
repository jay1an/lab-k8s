import { Link, useParams } from "react-router-dom";
import { Alert, EmptyState, ErrorState, PageHeader, Pill, Section, Skeleton } from "../components/ui";
import { useAsync } from "../hooks/useAsync";
import { usePortal } from "../portal/PortalProvider";
import { r15Client } from "../api/r15-adapter";
import { copy } from "../i18n/zh";

export function EnvironmentDetailPage() {
  const { environmentId } = useParams<{ environmentId: string }>();
  const { api, env } = usePortal();
  const client = r15Client(api);
  const state = useAsync(() => env.mode === "fixture" ? Promise.resolve(null) : client.getEnvironment(environmentId ?? ""), [env.mode, environmentId]);
  return (
    <>
      <PageHeader title={state.data?.name ?? copy.environments.detailTitle} description={state.data?.description ?? copy.environments.detailDesc} actions={<Link className="btn btn-ghost" to="/environments">{copy.environments.backCatalog}</Link>} />
      <Section title={copy.environments.versionsTitle} description={copy.environments.versionsDesc}>
        {state.loading ? <Skeleton lines={3} /> : null}
        {state.error ? <ErrorState error={state.error} onRetry={state.reload} /> : null}
        {!state.loading && !state.error && !state.data ? <EmptyState title={copy.environments.emptyTitle} hint={copy.environments.emptyHint} /> : null}
        {state.data?.versions.map((version) => (
          <article className="node-card" key={version.version_id}>
            <header className="node-head"><div><h3>{version.version_label}</h3><p className="muted small">{version.status}</p></div><Pill tone={version.status === "published" ? "success" : version.status === "revoked" ? "danger" : "neutral"}>{version.status}</Pill></header>
            <p>Python {version.python_version ?? "—"} · CUDA {version.cuda_version ?? "—"} · PyTorch {version.pytorch_version ?? "—"} · IDE {version.ide_version ?? "—"}</p>
            {version.agent_versions ? <p className="muted small">{Object.entries(version.agent_versions).map(([k, v]) => `${k} ${v}`).join(" · ")}</p> : null}
            <p className="muted small">{copy.environments.publishedAt}：{version.published_at ?? "—"}</p>
          </article>
        ))}
      </Section>
      <Alert tone="info" title={copy.environments.upgradeTitle}>{copy.environments.upgradeBody}</Alert>
    </>
  );
}
