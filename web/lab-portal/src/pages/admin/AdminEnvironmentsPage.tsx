import { useState } from "react";
import { Alert, EmptyState, ErrorState, Field, PageHeader, Pill, Section, Skeleton } from "../../components/ui";
import { useAsync } from "../../hooks/useAsync";
import { usePortal } from "../../portal/PortalProvider";
import { r15Client } from "../../api/r15-adapter";
import type { Environment, EnvironmentVersion } from "../../api/environments";

export function AdminEnvironmentsPage() {
  const { api } = usePortal();
  const client = r15Client(api);
  const state = useAsync(() => client.adminListEnvironments(), []);
  const [error, setError] = useState<unknown>(null);
  const [envId, setEnvId] = useState("");
  const [name, setName] = useState("");
  const [series, setSeries] = useState("cpu-dev");
  const [description, setDescription] = useState("");
  const [selected, setSelected] = useState("");
  const [versionLabel, setVersionLabel] = useState("");
  const [imageRef, setImageRef] = useState("");
  const [python, setPython] = useState("");
  const [cuda, setCuda] = useState("");
  const [pytorch, setPytorch] = useState("");
  const [ide, setIde] = useState("");
  const [buildEvidence, setBuildEvidence] = useState("");
  const [verifyEvidence, setVerifyEvidence] = useState("");
  const [templateId, setTemplateId] = useState("");
  const [templateVersionId, setTemplateVersionId] = useState("");
  const [reasons, setReasons] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);

  const run = async (fn: () => Promise<unknown>, reset?: () => void) => {
    setBusy(true); setError(null);
    try { await fn(); reset?.(); state.reload(); } catch (failure) { setError(failure); } finally { setBusy(false); }
  };

  return (
    <>
      <PageHeader title="环境与版本管理" description="仅 Lab 管理员；人工登记不可变版本，发布前必须有真实构建/启动证据与 Coder 模板绑定。" />
      {error ? <ErrorState error={error} compact /> : null}
      <Section title="新建环境" description="环境 ID 为稳定标识；同一环境下的版本不可变。">
        <div className="form-grid">
          <Field label="环境 ID" required><input value={envId} onChange={(e) => setEnvId(e.target.value)} placeholder="cpu-dev" /></Field>
          <Field label="中文名称" required><input value={name} onChange={(e) => setName(e.target.value)} /></Field>
          <Field label="系列" required>
            <select value={series} onChange={(e) => setSeries(e.target.value)}>
              <option value="cpu-dev">cpu-dev</option><option value="cuda-dev">cuda-dev</option><option value="pytorch-gpu">pytorch-gpu</option>
            </select>
          </Field>
          <Field label="说明"><input value={description} onChange={(e) => setDescription(e.target.value)} /></Field>
        </div>
        <div className="form-actions">
          <button type="button" className="btn btn-primary" disabled={busy || !envId.trim() || !name.trim()} onClick={() => run(() => client.adminCreateEnvironment({ environment_id: envId.trim(), name: name.trim(), series, description: description.trim() || undefined }, crypto.randomUUID()), () => { setEnvId(""); setName(""); setDescription(""); })}>创建环境</button>
        </div>
      </Section>

      <Section title="登记新版本" description="draft/testing 阶段可先不填镜像；publish 需绑定已构建摘要与模板版本。">
        <div className="form-grid">
          <Field label="环境" required>
            <select value={selected} onChange={(e) => setSelected(e.target.value)}>
              <option value="">选择环境</option>
              {state.data?.items.map((environment) => <option key={environment.environment_id} value={environment.environment_id}>{environment.name}</option>)}
            </select>
          </Field>
          <Field label="版本标签" required><input value={versionLabel} onChange={(e) => setVersionLabel(e.target.value)} placeholder="2026.11-r1" /></Field>
          <Field label="镜像 digest（可后填）"><input value={imageRef} onChange={(e) => setImageRef(e.target.value)} placeholder="registry/...@sha256:..." /></Field>
          <Field label="Python"><input value={python} onChange={(e) => setPython(e.target.value)} /></Field>
          <Field label="CUDA"><input value={cuda} onChange={(e) => setCuda(e.target.value)} /></Field>
          <Field label="PyTorch"><input value={pytorch} onChange={(e) => setPytorch(e.target.value)} /></Field>
          <Field label="IDE 版本"><input value={ide} onChange={(e) => setIde(e.target.value)} /></Field>
          <Field label="构建证据"><input value={buildEvidence} onChange={(e) => setBuildEvidence(e.target.value)} /></Field>
          <Field label="启动验证证据"><input value={verifyEvidence} onChange={(e) => setVerifyEvidence(e.target.value)} /></Field>
          <Field label="Coder 模板 ID"><input value={templateId} onChange={(e) => setTemplateId(e.target.value)} /></Field>
          <Field label="Coder 模板版本 ID"><input value={templateVersionId} onChange={(e) => setTemplateVersionId(e.target.value)} /></Field>
        </div>
        <div className="form-actions">
          <button type="button" className="btn btn-primary" disabled={busy || !selected || !versionLabel.trim()} onClick={() => run(() => client.adminCreateVersion(selected, { version_label: versionLabel.trim(), image_ref: imageRef.trim() || undefined, python_version: python.trim() || undefined, cuda_version: cuda.trim() || undefined, pytorch_version: pytorch.trim() || undefined, ide_version: ide.trim() || undefined, build_evidence: buildEvidence.trim() || undefined, verification_evidence: verifyEvidence.trim() || undefined, coder_template_id: templateId.trim() || undefined, coder_template_version_id: templateVersionId.trim() || undefined }, crypto.randomUUID()), () => setVersionLabel(""))}>登记版本</button>
        </div>
      </Section>

      <Section title="版本生命周期" description="发布前校验真实证据；弃用/撤销不删除镜像，也不自动替换运行中的工作区。">
        {state.loading ? <Skeleton lines={4} /> : null}
        {state.error ? <ErrorState error={state.error} onRetry={state.reload} /> : null}
        {state.data?.items.length === 0 ? <EmptyState title="还没有环境" hint="先创建环境并登记版本。" /> : null}
        {state.data?.items.map((environment: Environment) => (
          <article className="node-card" key={environment.environment_id}>
            <header className="node-head"><div><h3>{environment.name}</h3><p className="muted small">{environment.environment_id} · {environment.series}</p></div></header>
            {environment.versions.length === 0 ? <p className="muted">暂无版本。</p> : environment.versions.map((version: EnvironmentVersion) => (
              <div key={version.version_id} className="form-actions">
                <strong>{version.version_label}</strong>
                <Pill tone={version.status === "published" ? "success" : version.status === "revoked" ? "danger" : "neutral"}>{version.status}</Pill>
                <span className="muted small">Python {version.python_version ?? "—"} · CUDA {version.cuda_version ?? "—"} · PyTorch {version.pytorch_version ?? "—"}</span>
                <input value={reasons[version.version_id] ?? ""} onChange={(e) => setReasons((prev) => ({ ...prev, [version.version_id]: e.target.value }))} placeholder="操作理由（发布/弃用/撤销必填）" maxLength={2000} />
                {version.status !== "published" && version.status !== "revoked" ? (
                  <button type="button" className="btn btn-small btn-primary" disabled={busy || !(reasons[version.version_id] ?? "").trim()} onClick={() => run(() => client.adminPublish(environment.environment_id, version.version_id, reasons[version.version_id], crypto.randomUUID()))}>发布</button>
                ) : null}
                {version.status === "published" ? (
                  <button type="button" className="btn btn-small btn-secondary" disabled={busy || !(reasons[version.version_id] ?? "").trim()} onClick={() => run(() => client.adminStatus(environment.environment_id, version.version_id, "deprecated", reasons[version.version_id], crypto.randomUUID()))}>弃用</button>
                ) : null}
                {version.status !== "revoked" ? (
                  <button type="button" className="btn btn-small btn-ghost" disabled={busy || !(reasons[version.version_id] ?? "").trim()} onClick={() => run(() => client.adminStatus(environment.environment_id, version.version_id, "revoked", reasons[version.version_id], crypto.randomUUID()))}>撤销</button>
                ) : null}
              </div>
            ))}
          </article>
        ))}
      </Section>
      <Alert tone="info" title="人工处理">发布不会自动构建镜像；撤销只阻止新建/重启，既有运行进程由管理员协调。</Alert>
    </>
  );
}
