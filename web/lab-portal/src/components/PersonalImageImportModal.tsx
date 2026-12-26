import { useEffect, useRef, useState } from "react";
import { personalImageStatusLabel, personalImageStatusTone, type PersonalImage, type PersonalImageCapabilities, type PersonalImagePool, type PersonalImageSource } from "../api/personal_images";
import { formatBytes } from "../lib/format";
import { personalImageErrorMessage, uploadPersonalImageFile } from "../lib/personal_image_upload";
import { usePortal } from "../portal/PortalProvider";
import { Alert, Field, Modal, Pill } from "./ui";

export type PersonalImageImportTarget = { kind: "new" } | { kind: "resume"; item: PersonalImage };

function validRegistryReference(reference: string, registries: string[]): boolean {
  if (!reference || reference.includes("://") || /\s/.test(reference)) return false;
  if (!registries.some((prefix) => reference.startsWith(prefix))) return false;
  const withoutDigest = reference.replace(/@sha256:[0-9a-f]{64}$/i, "");
  return !withoutDigest.includes("@");
}

export function PersonalImageImportModal({
  capabilities,
  target,
  onClose,
  onChanged,
}: {
  capabilities: PersonalImageCapabilities;
  target: PersonalImageImportTarget;
  onClose: () => void;
  onChanged: () => void;
}) {
  const { api } = usePortal();
  const resuming = target.kind === "resume";
  const initialItem = resuming ? target.item : null;
  const [item, setItem] = useState<PersonalImage | null>(initialItem);
  const [name, setName] = useState(initialItem?.name ?? "");
  const [pool, setPool] = useState<PersonalImagePool>(initialItem?.pool ?? "cpu");
  const [source, setSource] = useState<PersonalImageSource>(initialItem?.source === "registry" ? "registry" : "upload");
  const [allowPublic, setAllowPublic] = useState(initialItem?.allow_public === true);
  const [reference, setReference] = useState(initialItem?.reference ?? "");
  const [file, setFile] = useState<File | null>(null);
  const [progress, setProgress] = useState({ offset: initialItem?.offset ?? 0, total: initialItem?.size_bytes ?? 0 });
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const [attempted, setAttempted] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [dragActive, setDragActive] = useState(false);
  const controllerRef = useRef<AbortController | null>(null);
  const busyRef = useRef(false);
  const cancellingRef = useRef(false);
  const registries = capabilities.registries ?? [];
  const canRegistry = registries.length > 0;
  const locked = busy || Boolean(item);
  const showUpload = source === "upload";

  useEffect(() => () => { controllerRef.current?.abort(); }, []);
  useEffect(() => {
    if (!canRegistry && source === "registry") setSource("upload");
  }, [canRegistry, source]);

  const chooseFile = (next: File | null) => {
    if (busy || done) return;
    setFile(next);
    setError(null);
  };

  const submit = async () => {
    if (busyRef.current || done) return;
    busyRef.current = true;
    setError(null);
    cancellingRef.current = false;
    const selectedFile = file;
    try {
      let current = item;
      if (!current) {
        if (!name.trim()) throw new Error("请填写镜像名称。");
        if (source === "registry") {
          if (!canRegistry) throw new Error("当前没有允许的仓库。");
          if (!validRegistryReference(reference.trim(), registries)) throw new Error("请填写允许列表中的公开仓库引用。");
          if (!api.createPersonalImage) throw new Error("当前环境不支持个人镜像导入。");
          setBusy(true);
          current = await api.createPersonalImage({ name: name.trim(), pool, source: "registry", reference: reference.trim(), allow_public: !capabilities.private_only && allowPublic }, crypto.randomUUID());
          setItem(current);
          setDone(true);
          setBusy(false);
          onChanged();
          return;
        }
        if (!selectedFile) throw new Error("请选择镜像文件。");
        if (!selectedFile.name.toLowerCase().endsWith(".tar")) throw new Error("请选择 Docker save tar 或 OCI archive（.tar）文件。");
        if (selectedFile.size <= 0) throw new Error("镜像文件不能为空。");
        if (selectedFile.size > capabilities.max_bytes) throw new Error(`文件超过上限 ${formatBytes(capabilities.max_bytes)}。`);
        if (!api.createPersonalImage) throw new Error("当前环境不支持个人镜像导入。");
        setBusy(true);
        current = await api.createPersonalImage({ name: name.trim(), pool, source: "upload", size_bytes: selectedFile.size, allow_public: !capabilities.private_only && allowPublic }, crypto.randomUUID());
        setItem(current);
        setProgress({ offset: current.offset, total: current.size_bytes ?? selectedFile.size });
      }
      if (current.source === "upload") {
        if (!selectedFile) throw new Error("请选择原镜像文件继续上传。");
        const controller = new AbortController();
        controllerRef.current = controller;
        const result = await uploadPersonalImageFile(api, current, selectedFile, capabilities.chunk_bytes, {
          signal: controller.signal,
          onProgress: (offset, total) => setProgress({ offset, total }),
        });
        if (cancellingRef.current) return;
        setItem(result);
        setDone(true);
        onChanged();
      }
    } catch (reason) {
      if (cancellingRef.current || (reason instanceof DOMException && reason.name === "AbortError")) return;
      setAttempted(true);
      setError(reason);
    } finally {
      controllerRef.current = null;
      busyRef.current = false;
      if (!cancellingRef.current) setBusy(false);
    }
  };

  const cancelUpload = async () => {
    if (!item) return;
    cancellingRef.current = true;
    controllerRef.current?.abort();
    setBusy(true);
    setError(null);
    try {
      if (!api.revokePersonalImage) throw new Error("当前环境不支持取消上传。");
      const result = await api.revokePersonalImage(item.id, crypto.randomUUID(), item.status);
      setItem(result);
      setDone(true);
      onChanged();
    } catch (reason) {
      setError(reason);
    } finally {
      setBusy(false);
      cancellingRef.current = false;
    }
  };

  const close = () => { if (!busy) onClose(); };
  const progressTotal = progress.total || item?.size_bytes || 0;
  const percent = progressTotal > 0 ? Math.min(100, Math.round((progress.offset / progressTotal) * 100)) : 0;
  const uploadStillOpen = Boolean(item && item.source === "upload" && !done);
  const title = resuming ? "继续上传镜像" : "导入镜像";

  return (
    <Modal
      title={title}
      description={canRegistry ? "上传镜像文件或从仓库导入。" : undefined}
      onClose={close}
      footer={<>
        <button type="button" className="btn btn-ghost" onClick={close} disabled={busy}>{done || item ? "关闭" : "取消"}</button>
        {!done ? <button type="button" className="btn btn-primary" onClick={submit} disabled={busy}>{busy ? "处理中…" : attempted ? "重试" : resuming ? "继续上传" : "开始导入"}</button> : null}
      </>}
    >
      <p className="muted small">
        支持格式：Docker save tar / OCI archive；单文件最大 {formatBytes(capabilities.max_bytes)}。
        {canRegistry ? ` 允许的仓库：${registries.join("、")}` : " 当前只开放上传文件。"}
      </p>
      <div className="form-grid">
        <Field label="镜像名称" required><input value={name} onChange={(event) => setName(event.target.value)} maxLength={100} disabled={locked} /></Field>
        <Field label="资源池" required>
          <select value={pool} onChange={(event) => setPool(event.target.value as PersonalImagePool)} disabled={locked}>
            <option value="cpu">CPU</option>
            {!capabilities.cpu_only && <option value="gpu-standard">标准 GPU</option>}
          </select>
        </Field>
        {!resuming ? (
          <Field label="来源" required>
            <select value={source} onChange={(event) => setSource(event.target.value as PersonalImageSource)} disabled={locked || !canRegistry}>
              <option value="upload">上传文件</option>
              {canRegistry ? <option value="registry">仓库引用</option> : null}
            </select>
          </Field>
        ) : null}
      </div>
      {resuming ? <p className="muted small">继续原上传：需要重新选择同一个文件，系统会核对已上传分块。</p> : null}
      {showUpload ? (
        <div
          className={`dropzone${dragActive ? " dropzone-active" : ""}`}
          onDragOver={(event) => { event.preventDefault(); if (!busy && !done) setDragActive(true); }}
          onDragLeave={() => setDragActive(false)}
          onDrop={(event) => { event.preventDefault(); setDragActive(false); chooseFile(event.dataTransfer.files?.[0] ?? null); }}
        >
          <input
            type="file"
            accept=".tar"
            aria-label="选择镜像文件"
            disabled={busy || done}
            onChange={(event) => chooseFile(event.target.files?.[0] ?? null)}
          />
          <span className="muted small">将 .tar 文件拖到此处，或点击选择文件。</span>
          {file ? <span className="mono">已选择：{file.name} · {formatBytes(file.size)}</span> : <span className="muted small">尚未选择文件。</span>}
        </div>
      ) : (
        <Field label="仓库引用" required hint="只接受允许列表中的公开 repo:tag 或 repo@sha256 引用，不要填写下载地址或凭据。">
          <input value={reference} onChange={(event) => setReference(event.target.value)} placeholder="registry.example/public/team/image:tag" disabled={locked} />
        </Field>
      )}
      {!capabilities.private_only ? <label className="checkbox-row">
        <input type="checkbox" checked={allowPublic} onChange={(event) => setAllowPublic(event.target.checked)} disabled={locked} />
        允许管理员公开此镜像（默认关闭；公开前管理员还会确认）
      </label> : null}
      {item ? (
        <div className="form-actions">
          <Pill tone={personalImageStatusTone(item.status)}>{personalImageStatusLabel(item.status)}</Pill>
          {item.source === "upload" && (!done || progressTotal > 0) ? (
            <>
              <progress className="upload-progress" value={progress.offset} max={Math.max(1, progressTotal)} />
              <span className="muted small">{formatBytes(progress.offset)} / {formatBytes(progressTotal)} · {percent}%</span>
            </>
          ) : null}
          {uploadStillOpen && item.status === "uploading" && busy ? <button type="button" className="btn btn-small btn-secondary" onClick={cancelUpload}>取消上传</button> : null}
        </div>
      ) : null}
      {done ? <Alert tone="success" title="已提交">{item?.status === "revoked" ? "已取消。" : item?.source === "upload" ? "已上传，正在自动检查。通过检查和审核后才会出现在创建工作区。" : "已提交，正在自动检查。通过检查和审核后才会出现在创建工作区。"}</Alert> : null}
      {error ? <Alert tone="danger" title="导入未完成">{personalImageErrorMessage(error)}</Alert> : null}
    </Modal>
  );
}
