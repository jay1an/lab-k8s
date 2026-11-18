# R15 联合执行：受控模板/版本与 CPU 生命周期

未执行；所有命令由统筹在联合窗口运行。凭据只经统筹受控维护通道取得，不开放公共密码登录、
不 SQL 造 token、不给成员 owner。

## 1. 前置（已由统筹完成的部分不复述）

两个试点 Home 已 READY/100GiB；控制服务/主机安装完成；Runtime 需在 R15A 修复后重建镜像并
恢复。模板导入门与真实 build gate 分开：导入成功不等于 build 允许，build 仍由 Policy gate +
Runtime 准入决定。

## 2. 顺序

1. 有限准入 + public CA：stage A/B（`platform/r14/render-runtime.sh`/`render-publish.sh`，
   同一 `--tls-dir`），两 owner 严格限制。
2. 发布受控模板版本：管理员在受控维护通道取得管理 token（不打印），执行
   `template-import.sh --mode free-gate|acl --image-catalog profiles/environment-catalog.example.yaml
   --default-environment cpu-vscode-web-v4-145-2 -var-file profiles/cpu-small.tfvars ...`；
   version 请求带上 `image_catalog`（JSON）与 `default_environment`，读回 template/version ID。
3. CPU 开放：Policy 按有效授权投影额度（24 vCPU/64 GiB/100 GiB + Grant），确认允许后再对成员
   发布；成员仅能在官方 Coder UI/API 选择已批准 environment 版本，不能填 image/tag/namespace。
4. 成员创建 → Pod Running（lab-t4-0x）→ Home 读写 → Policy 账本 COMMITTED。
5. **environment 参数是不可变的**（`mutable=false`）：已有工作区不能原地改版本。变更路径是：
   停止旧工作区并等待 `released=true` → 以同一 owner/Home 新建一个工作区并选择新 environment
   （新实例、同一 Home 文件）；不自动替换正在运行的工作区，也不声称原实例可更新。
   迁移/重建由用户显式执行，旧工作区待其确认后再删除。
6. 删除工作区仍保留 Home 文件；deprecated/revoked 版本的语义由统筹设计，本轮不实现自动迁移。

## 3. 校验

- 每个 environment 值必须是 `@sha256:` 摘要，且来自已批准 catalog；
- Namespace/claim/UID 来自真实 registration，不由用户填写；
- 同一 Home 在两个工作区间不共享并发写入；删除一个不影响另一个；
- 新版本与旧版本可并存（不同 template version），用户显式停止后再重建。

## 4. 待现场

IDE `*.apps` 通配 DNS/TLS、dsh Web 入口路径/WS 代理验证、真实 GPU 型号（3090/4090/A100）绑定
与混卡约束（本机仅 T4，合成验证）。
