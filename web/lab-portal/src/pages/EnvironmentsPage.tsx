import { Link } from "react-router-dom";
import { useAsync } from "../hooks/useAsync";
import { r15Client } from "../api/r15-adapter";
import { ApiError } from "../api/client";
import { Alert, EmptyState, ErrorState, PageHeader, Pill, Section, Skeleton } from "../components/ui";
import { copy } from "../i18n/zh";
import { usePortal } from "../portal/PortalProvider";
import { PersonalImagesSection } from "../components/PersonalImagesSection";


export function EnvironmentsPage() {
  const { api, env } = usePortal();
  const client = r15Client(api);
  const state = useAsync(() => env.mode === 'fixture' ? Promise.resolve({ items: [] }) : client.listEnvironments(), [env.mode]);
  const unavailable = state.error instanceof ApiError && (state.error.status === 404 || state.error.status === 501);
  const items = state.data?.items ?? [];

  return (
    <>
      <PageHeader
        title={copy.environments.title}
        description={copy.environments.subtitle}
        actions={<Link className="btn btn-primary" to="/environments/request">{copy.environments.requestNew}</Link>}
      />
      <PersonalImagesSection />
      {env.mode === 'fixture' || unavailable ? (
        <Alert tone="info" title={copy.environments.pendingTitle}>{copy.environments.pendingBody}</Alert>
      ) : null}
      <Section title={copy.environments.catalogTitle} description={copy.environments.catalogDesc}>
        {state.loading ? <Skeleton lines={4} /> : null}
        {state.error && !unavailable ? <ErrorState error={state.error} onRetry={state.reload} /> : null}
        {!state.loading && !state.error && items.length === 0 ? (
          <EmptyState title={copy.environments.emptyTitle} hint={copy.environments.emptyHint} />
        ) : null}
        {items.map((env) => (
          <article className="node-card" key={env.environment_id}>
            <header className="node-head"><div><h3><Link to={`/environments/${env.environment_id}`}>{env.name}</Link></h3><p className="muted small">{env.environment_id} · {env.series}</p></div></header>
            <p>{env.description}</p>
            <ul className="plain-list">
              {env.versions.filter((v) => v.status === "published").map((v) => (
                <li key={v.version_id}>
                  <strong>{v.version_label}</strong>{" "}
                  <Pill tone="success">{v.status}</Pill>{" "}
                  <span className="muted small">Python {v.python_version ?? "—"} · CUDA {v.cuda_version ?? "—"} · PyTorch {v.pytorch_version ?? "—"} · IDE {v.ide_version ?? "—"}</span>
                  {v.agent_versions && Object.keys(v.agent_versions).length > 0 ? (
                    <span className="muted small"> · {Object.entries(v.agent_versions).map(([k, val]) => `${k} ${val}`).join(" / ")}</span>
                  ) : null}
                </li>
              ))}
            </ul>
          </article>
        ))}
      </Section>
    </>
  );
}
