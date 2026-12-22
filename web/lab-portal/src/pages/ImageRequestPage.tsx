import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Alert, EmptyState, ErrorState, Field, PageHeader, Section, Skeleton } from "../components/ui";
import { useAsync } from "../hooks/useAsync";
import { r15Client } from "../api/r15-adapter";
import { ApiError } from "../api/client";
import { copy } from "../i18n/zh";
import { usePortal } from "../portal/PortalProvider";
import { parseImagePackages } from "../lib/image_request_packages";


export function ImageRequestPage() {
  const { api, env } = usePortal();
  const client = r15Client(api);
  const [search] = useSearchParams();
  const [purpose, setPurpose] = useState("");
  const [software, setSoftware] = useState("");
  const [base, setBase] = useState("");
  const [gpu, setGpu] = useState(false);
  const [nvcc, setNvcc] = useState(false);
  const [notes, setNotes] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const requests = useAsync(() => env.mode === 'fixture' ? Promise.resolve({ items: [] }) : client.listMyImageRequests(), [env.mode]);
  const catalog = useAsync(() => env.mode === 'fixture' ? Promise.resolve({ items: [] }) : client.listEnvironments(), [env.mode]);
  const baseOptions = useMemo(() => (catalog.data?.items ?? []).filter((environment) => environment.versions.some((version) => version.status === "published")), [catalog.data]);
  const requestedBase = search.get("environment") ?? search.get("environment_id") ?? search.get("related_environment_id") ?? "";
  const parsed = useMemo(() => parseImagePackages(software), [software]);

  useEffect(() => {
    if (baseOptions.length === 0) return;
    if (base && baseOptions.some((option) => option.environment_id === base)) return;
    const preferred = baseOptions.find((option) => option.environment_id === requestedBase) ?? baseOptions[0];
    if (preferred && base !== preferred.environment_id) setBase(preferred.environment_id);
  }, [baseOptions, requestedBase, base]);

  const submit = async () => {
    if (!purpose.trim() || !software.trim() || !base.trim()) {
      setError(new Error(!base.trim() ? copy.environments.baseRequired : copy.environments.required));
      return;
    }
    if (parsed.error) {
      setError(null);
      return;
    }
    setBusy(true);
    setError(null);
    if (env.mode === 'fixture') {
      setError(new Error(copy.environments.pendingSubmit));
      setBusy(false);
      return;
    }
    try {
      const fullPurpose = notes.trim() ? `${purpose.trim()}\n\n${copy.environments.notes}：${notes.trim()}` : purpose.trim();
      const selectedBase = baseOptions.find((option) => option.environment_id === base);
      await client.createImageRequest({
        purpose: fullPurpose,
        base_environment: selectedBase ? selectedBase.environment_id : base.trim(),
        packages: parsed.packages,
        gpu_required: gpu,
        nvcc_required: nvcc,
        ...(selectedBase ? { related_environment_id: selectedBase.environment_id } : {}),
      }, crypto.randomUUID());
      setPurpose(""); setSoftware(""); setBase(""); setNotes(""); setGpu(false); setNvcc(false);
      requests.reload();
    } catch (reason) {
      setError(reason);
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <PageHeader
        title={copy.environments.requestTitle}
        description={copy.environments.requestDesc}
        actions={<Link className="btn btn-ghost" to="/environments">{copy.environments.backCatalog}</Link>}
      />
      {env.mode === 'fixture' ? <Alert tone="info" title={copy.environments.pendingTitle}>{copy.environments.pendingBody}</Alert> : null}
      <Section title={copy.environments.formTitle} description={copy.environments.formDesc}>
        <div className="form-grid">
          <Field label={copy.environments.purpose} required>
            <input value={purpose} onChange={(event) => setPurpose(event.target.value)} maxLength={500} />
          </Field>
          <Field label={copy.environments.software} required>
            <textarea value={software} onChange={(event) => setSoftware(event.target.value)} rows={3} placeholder="numpy==1.26.4 或 numpy 1.26.4" />
            {parsed.error ? <span className="field-hint field-error" role="alert">{parsed.error}</span> : null}
          </Field>
          <Field label={copy.environments.base} required>
            {baseOptions.length > 0 ? (
              <select value={base} onChange={(event) => setBase(event.target.value)}>
                {baseOptions.map((environment) => <option key={environment.environment_id} value={environment.environment_id}>{environment.name}</option>)}
              </select>
            ) : (
              <input value={base} onChange={(event) => setBase(event.target.value)} maxLength={200} placeholder="例如 cpu-dev" />
            )}
          </Field>
          <Field label={copy.environments.notes}>
            <textarea value={notes} onChange={(event) => setNotes(event.target.value)} maxLength={1000} rows={3} />
          </Field>
        </div>
        <div className="form-actions">
          <label><input type="checkbox" checked={gpu} onChange={(event) => setGpu(event.target.checked)} /> {copy.environments.gpuNeed}</label>
          <label><input type="checkbox" checked={nvcc} onChange={(event) => setNvcc(event.target.checked)} /> {copy.environments.nvccNeed}</label>
        </div>
        {error ? (
          error instanceof ApiError ? <ErrorState error={error} compact /> : <p className='field-error' role='alert'>{error instanceof Error ? error.message : '提交失败'}</p>
        ) : null}
        <div className="form-actions">
          <button type="button" className="btn btn-primary" onClick={submit} disabled={busy}>{busy ? copy.environments.submitting : copy.environments.submit}</button>
          <span className="muted small">{copy.environments.manualNote}</span>
        </div>
      </Section>

      <Section title={copy.environments.myRequestsTitle} description={copy.environments.myRequestsDesc}>
        {requests.loading ? <Skeleton lines={3} /> : null}
        {requests.error ? <ErrorState error={requests.error} onRetry={requests.reload} /> : null}
        {requests.data && requests.data.items.length === 0 ? <EmptyState title={copy.environments.myRequestsEmpty} hint={copy.environments.myRequestsEmptyHint} /> : null}
        {requests.data?.items.map((request) => (
          <article className="node-card" key={request.request_id}>
            <header className="node-head">
              <div><h3>{request.purpose}</h3><p className="muted small">{request.base_environment || "—"} · {request.status}</p></div>
              {request.status === "pending" ? (
                <button type="button" className="btn btn-small btn-secondary" onClick={async () => {
                  await client.cancelImageRequest(request.request_id, "requested by user", crypto.randomUUID());
                  requests.reload();
                }}>{copy.environments.cancel}</button>
              ) : null}
            </header>
            <p className="muted small">{request.packages.map((pkg) => `${pkg.name} ${pkg.version ?? ""}`).join(" · ")}</p>
            {request.admin_reason ? <p>{copy.environments.reviewReason}：{request.admin_reason}</p> : null}
            {request.delivered_environment_version_id ? <p>{copy.environments.deliveredVersion}：{request.delivered_environment_version_id}</p> : null}
          </article>
        ))}
      </Section>
    </>
  );
}
