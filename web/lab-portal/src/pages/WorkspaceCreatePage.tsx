import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Alert, Field, PageHeader, Section, Skeleton } from "../components/ui";
import { usePortal } from "../portal/PortalProvider";
import { useAsync } from "../hooks/useAsync";
import { r15Client } from "../api/r15-adapter";
import { formatBytes } from "../lib/format";
import type { GPUType } from "../api/environments";

export function WorkspaceCreatePage() {
  const { api, me } = usePortal();
  const [params] = useSearchParams();
  const pool = params.get("pool") === "gpu-premium" ? "gpu-premium" : "gpu-standard";
  const client = r15Client(api);
  const types = useAsync(() => client.listGPUTypes(), [api]);
  const envs = useAsync(() => client.listEnvironments(), [api]);
  const [typeId, setTypeId] = useState("");
  const [environmentId, setEnvironmentId] = useState("");
  const tier = pool === "gpu-premium" ? "premium" : "standard";
  const models = (types.data?.items ?? []).filter((type) => type.tier === tier);
  const selected = models.find((type) => type.type_id === typeId) ?? null;
  const blocked = (type: GPUType) => !type.schedulable || !type.capacity_known || !type.whole_card || type.mixed_card_node || type.available === null || type.available <= 0;
  const published = (envs.data?.items ?? []).flatMap((env) => env.versions.filter((v) => v.status === "published").map((v) => ({ env, version: v }))).filter(({ env, version }) => {
    const declared = (version as { gpu_tiers?: string[]; gpu_type_ids?: string[] }).gpu_tiers;
    if (declared) return declared.includes(tier);
    const ids = (version as { gpu_type_ids?: string[] }).gpu_type_ids;
    if (ids) return ids.includes(typeId);
    // Until W2/W3 creation-options expose compatibility, exclude obvious CPU-only environments.
    return !/cpu|vscode/i.test(`${env.name} ${env.environment_id} ${version.version_label}`);
  });
  const selectedEnv = published.find(({ version }) => version.version_id === environmentId);
  const capacity = selected?.available ?? null;
  const canCreate = Boolean(selected && selectedEnv && capacity !== null && capacity > 0);
  const templateSlug = pool === 'gpu-premium' ? 'lab-gpu-premium' : 'lab-gpu-t4';
  const coderEnvironment = selectedEnv ? `${selectedEnv.env.environment_id}@${selectedEnv.version.version_id}` : '';
  const templateUrl = `/templates/${templateSlug}/workspace?param.cpu=1&param.memory=2&param.gpu_type_id=${encodeURIComponent(typeId)}&param.environment=${encodeURIComponent(coderEnvironment)}`;
  return (
    <>
      <PageHeader title={`创建${pool === "gpu-premium" ? "高级" : "标准"} GPU 工作区`} description="在获授权等级内选择型号和兼容环境；CPU/内存从账号现有额度分配，首版一次一张。" actions={<Link className="btn btn-ghost" to="/">返回总览</Link>} />
      {!me?.grants.some((grant) => grant.spec.pool === pool && grant.state === "ACTIVE") ? (
        <Alert tone="warning" title="尚未获得该等级授权">请先在资源池申请并等待管理员审批；未获授权的创建会被 Policy 拒绝。</Alert>
      ) : null}
      <Section title="GPU 型号" description="可用量来自最近一次快照；已满或采样未知的型号不可选。">
        {types.loading ? <Skeleton lines={3} /> : null}
        {types.error ? <Alert tone="warning" title="型号目录不可用">无法确认可用型号与容量，暂不能创建。</Alert> : null}
        <div className="form-grid">
          <Field label="型号" required>
            <select value={typeId} onChange={(e) => setTypeId(e.target.value)}>
              <option value="">选择型号</option>
              {models.map((type) => <option key={type.type_id} value={type.type_id} disabled={blocked(type)}>{type.product_name}{type.available != null ? ` · 可用 ${type.available}` : " · 容量未知"}</option>)}
            </select>
          </Field>
          <Field label="环境版本" required>
            <select value={environmentId} onChange={(e) => setEnvironmentId(e.target.value)} disabled={!selected}>
              <option value="">{selected ? "选择已批准且兼容的环境" : "先选择型号"}</option>
              {published.map(({ env, version }) => <option key={version.version_id} value={version.version_id}>{env.name} / {version.version_label}</option>)}
            </select>
          </Field>
        </div>
        {selected ? <p className="muted small">{selected.product_name} · 显存 {selected.visible_memory_bytes ? formatBytes(selected.visible_memory_bytes) : selected.nominal_memory_bytes ? formatBytes(selected.nominal_memory_bytes) : "未提供"} · 整卡 1 张 · {selected.available} 张可用</p> : null}
        {selectedEnv ? <p className="muted small">环境：{selectedEnv.env.name} / {selectedEnv.version.version_label}；GPU 兼容性以管理员登记为准。</p> : null}
      </Section>
      <Section title="账号额度" description="CPU/内存使用账号现有额度；不会因 GPU 授权提高长期额度。">
        <p className="muted small">CPU 可用 {me?.usage.effective.cpu_millicores != null ? `${(me.usage.effective.cpu_millicores / 1000).toFixed(2)} vCPU` : "未知"} · 内存可用 {me?.usage.effective.memory_bytes != null ? formatBytes(me.usage.effective.memory_bytes) : "未知"}</p>
        <p className="quota-footnote">创建由官方 Coder 模板执行；当前参数入口尚未与 W3 模板版本接通时，将转到模板选择页，不伪造创建成功。</p>
      </Section>
      {canCreate ? <a className="btn btn-primary" href={templateUrl}>在 Coder 中创建</a> : <button className="btn btn-primary" disabled>在 Coder 中创建</button>}
    </>
  );
}
