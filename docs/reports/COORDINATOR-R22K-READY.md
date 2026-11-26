# R22K：网关修复通过，单 Runtime 包及未激活模板版本已准备

2026-11-26。W3 `500a9e7`/报告 `88b5dd4` 已合入中央 `a2f5f4e`、`f14c97a`。Runtime 网关经受控 flag/env 进入 projector，只生成单 IPv4 /32 TCP443；无效/空/CIDR/IPv6 无网关规则。中央历史网络 QA 原先硬编码旧IP，已仅将断言改为当前输入的网关，仍严格检查唯一地址、TCP443、默认拒绝/DNS等；四包 project/controller/admission/cmd 独立复测全通过。

## 已实际准备

- 从中央 `e606222` 构建 Linux/amd64 静态 Runtime 与一个173.3MiB非root OCI，复用本机缓存，无下载、无新工作区镜像构建。目录：`/home/jay1an/coder/development/target/prepare-runtime-r22k`。
- 发布入口只改变 Runtime image、追加受控 `.205` flag/env；四 owner、POD_NAME、所有其它参数、八份PVC UID/spec与门户保留。实际 server dry-run 通过，不 apply 整份旧部署。
- 官方 Coder 已实际导入**未激活新版本** `e4438569-8a58-40f8-a4c7-f04670f7946d`，provisioner succeeded。保持模板ID `68050cc3-94a0-4f31-95ba-8cefacb957fd`、原环境/image_catalog/镜像/全部其它变量；复用当前已验证上传源 file529db01a…，唯一变量变化是 coder_public_gateway_ip `.179→192.168.1.205`。没有再下载源码/provider/镜像。active仍为旧 `e40be3c5…`，未改ACL、工作区或磁盘。
- 现场 Policy 只读核对：pool_templates 将该模板固定映射cpu，handleAdmit从官方Coder核对build/version并写入准确binding；没有本次可编辑的独立静态版本白名单，也无该模板的environment_versions条目。保持既有准入，不编造version白名单表、不放开模板、不写Policy数据库或重启Policy。

## 已授权续接

仅节点缓存导入需用户控制终端sudo，密码不发聊天；不再申请同一完整试点范围确认：

```bash
sudo python3 /home/jay1an/coder/development/target/prepare-runtime-r22k/tools/host_import.py \
  --bundle /home/jay1an/coder/development/target/prepare-runtime-r22k --execute
```

预期 imported=true/count=1。随后统筹按顺序：

1. `python3 deploy/coder-candidate/home-pilot-r22/operator/publish_gateway.py --execute`，只发布一个Runtime及两项网关配置，等Ready和真实egress `.205/32:443`。
2. `python3 deploy/coder-candidate/home-pilot-r22/operator/gateway_template.py activate`，先核对实际新namespace策略，再仅切同模板active为已成功导入的新版本。
3. 只启动已有r22a测试workspace的**新版本**（正常成员会话，build body template_version_id必须显式指定新值；默认旧workspace会保留旧版本），保留1CPU/2Gi及Home。实查hostAliases、Agent下载/connected、连接接口与实际用户连接；完成后正常停止并等额度释放。不重做Home、磁盘容量、隔离或NAS矩阵。

旧10.0.0.179兼容路由仍供旧Home NFS使用，保持不动；不改Caddy/宿主网关、证书、不放开内部Coder3000、不绕TLS。当前尚未导入/发布新Runtime或激活模板，Agent仍未通过；上轮三workspace均停止、Home/文件/备份保留。所有worker无新任务，无需新W5轮次。

入口 `gateway_template.py` 的维护会话只用官方回环Coder、独立私有目录，token仅内存/不进参数；finally撤销会话并回收进程。版本/变量与来源证据在上述包的 checks/snapshots，敏感文件0600。
