# `r22a/blush-mollusk-13` 域名迁移操作单

## 已知只读事实

| 字段 | 值/来源 |
| --- | --- |
| owner | `0a985f29-705f-46bb-bf6d-caf0e8915d62` |
| workspace | `bed3deb4-e618-4b2b-86f4-5e4022e4d9aa` |
| namespace | `coder-u-0a985f29-705f-46bb-bf6d-caf0e8915d62` |
| 已知 Pod | `coder-bed3deb4-e618-4b2b-86f4-5e4022e4d9aa-7bbd577878-48c2f` |
| 已知 Pod UID | `7617cbb6-8e9b-459b-a76b-7c69ce5c1c2e`（R41 运行核对） |
| 旧 Pod 引用 | `coder-candidate.lab.internal`、`lab-coder-ca` |
| Agent | 已连接（同次核对） |
| 模板 | `lab-cpu-small`（当前活动版本以现场只读 API 为准） |
| build/规格/PVC UID/PV | **必须在现场只读 API/kubectl 读取后填入**，本文件不伪造 |

读取（只读，不启停）：

```sh
coder workspaces get blush-mollusk-13 -o json > /tmp/blush-before-workspace.json
coder workspace builds list blush-mollusk-13 -o json > /tmp/blush-before-builds.json
kubectl get pod -n coder-u-0a985f29-705f-46bb-bf6d-caf0e8915d62 \
  -l lab.example/workspace-id=bed3deb4-e618-4b2b-86f4-5e4022e4d9aa -o yaml
kubectl get pvc -n coder-u-0a985f29-705f-46bb-bf6d-caf0e8915d62 -o yaml
```

从结果记录：current build UUID、template version UUID、CPU/memory、GPU 0、Home PVC UID/PV、Agent 状态、Pod hostAliases/CA 引用。确认 Home 上已有测试标记（例如 `/home/<user>/r42-marker`）可读后才进入停机。

## 升级步骤（统筹在窗口执行）

1. 保存上述 JSON/YAML 和 Home 标记读回。
2. **先**导入/发布两个 R42 模板新版本（不切换活动版本），记录实际 CPU/T4 version UUID，把 UUID 填入 live release map；确认 Policy 环境/模板白名单接受新版本，错误版本仍拒绝。
3. 在 Coder 官方工作区流程停止 `blush-mollusk-13`，等待 Pod 退出并确认 Policy 预留释放；不要 delete 工作区、PVC 或 Home。
4. 用原 workspace ID 更新到新 CPU 版本（`coder update`/UI 的版本更新流程），再 start。模板上传时显式传经过比对的变量文件，例如
   `coder templates versions create lab-cpu-small --directory <unpacked> --variable-file <unpacked>/pilot.tfvars`；不要使用示例 release map 作为放行证据。
5. 等待 Agent 连接，核对：
   - workspace ID 不变；Home PVC UID/PV 不变；
   - 新 Pod 的 hostAliases 为 `coder.lab.apple1ab.site`，无 `lab-coder-ca`/`/etc/coder-ca`；
   - 网页终端执行 `pwd`，Home 测试标记可读；
   - VS Code Web 和桌面 VS Code 连接同一 workspace。
6. 若 Coder 拒绝原地版本更新（immutable/version 限制），停止并保留全部对象，记录实际错误；备选是经统筹批准用同一 owner/Home 新建 workspace，不删除旧 workspace，待验收后再决定退役。

## 旧版本/旧引用盘点

- `deploy/coder-pilot/workspace/main.tf` 默认 `coder_access_host = "coder-candidate.lab.internal"`。
- `profiles/cpu-small.tfvars`、`profiles/gpu-t4-r33.tfvars` 未覆盖 host，因此会继承旧默认；旧活动版本仍使用旧 host 和 `lab-coder-ca` 挂载。
- 新 profile `profiles/r42-cpu.tfvars`、`profiles/r42-gpu-t4.tfvars` 明确设置新 host 和 `coder_ca_config_map = ""`。
- 旧活动版本的默认值/profile/release 输入仍是恢复旧链路的来源；回退时恢复旧 Coder template version，仍保留 `lab-coder-ca` 与旧 host。
- 已停止的旧工作区下次启动仍按其模板版本使用旧 host/CA；若要迁移，逐工作区按上述步骤更新到新版本。旧 CA ConfigMap 不应由新版本挂载。已停止旧工作区需单独排期，不能假设随模板新版本自动切换。

## 回退

保留旧 `lab-cpu-small`/`lab-gpu-t4` 活动版本不删除。若新版本启动或连接失败：停止新 build，恢复旧 template version（和旧 CA/host 环境），再启动；不删除 workspace、PVC、Home。回退不会把新 Pod 的旧引用带入新版本。

## 现场待确认

- 活动版本 UUID、current build、PVC UID/PV 和实际规格必须现场只读读取。
- 新 Agent 下载/注册主机使用 `coder.lab.apple1ab.site`；镜像系统 CA 已验证公开链（见报告）。
- `blush-mollusk-13` 的网页终端/VS Code/Home 标记和两个模板首次启动需实机验收。
