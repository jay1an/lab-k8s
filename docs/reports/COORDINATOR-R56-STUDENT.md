# R56 学生流程验收 · 2026-12-22

基于 a493aef9。正式服务没有改版，未操作学生工作区。仅 R44 临时申请、临时提高单卡上限并获批，结束后撤销并复核原额度。

## 现网

- 学生和管理员通过 Keycloak 登录。申请和审批走 Policy API。R44 初始上限为零，批准前管理员需另调上限。Chromium 验证两项 CPU 和授权后的 T4 PyTorch 创建链接，撤权后 GPU 创建禁用。创建走真实 Coder API，1 核、2 GiB、1 张 T4。未全程点击浏览器。
- 官方 Coder 终端执行 pip install、Python 和 Jupyter 内核导入及 CUDA 运算。首次长命令检查无返回，短命令及压缩同一检查脚本后通过。包可能已有缓存，本轮未证明冷下载。Nextcloud 个人区经 DAV 上传 1280 个合成样本和训练脚本，经 /exchange 读取。lab-t4-01 上 PyTorch 2.7.1+cu128 训练 128 步，损失 0.69631 到 0.00059。新 Pod 中验证依赖、Jupyter 和模型恢复，验证集 256 个样本结果一致，网盘下载的权重 SHA-256 均为 211cb5a3068ea28f4a87e7fdf5bd538afa5cdc186ac92e87dae25e6f3a82586a。按摘要清理样本、脚本、权重与报告，删除临时工作区，使用和预留清零，4 卡空闲。
- 五个 Cloud 身份的共享库、上传入口、论文权限与返回门户通过。r22a、r22b 各有一位导师。R44 无导师且没有工作区公共卷授权。现场另一个运行工作区的 datasets、models 均只读。论文接收、审计、公共库发布最近一次任务成功。未给验收账号追加公共卷或导师权限。
- 操作脚本 scripts/review/r56/student.py，阶段 grant browser create install train stop start verify reload clean stop delete close。仅用于指定验收账号。已结束的 target/r56-gpu.json 阻止再次启动。浏览器检查 python3 -IBu scripts/review/r55/browser.py --request-form --gpu，仅在本地拦截新环境申请写请求。

## 隔离写入

- deploy/platform/nextcloud/library/app_integration_test.py 在临时 Nextcloud 验证 100 MiB 分 20 块发布、读回摘要、同名拒绝、跨学生只读、续传、撤权和模型发布。未向共享 NAS 写入测试样本。
- scripts/review/r46/second.py 以当前源码及 R46_ROUND=3、R46_AUDIT=1 运行，桌面和手机、保存撤回、退回补交、审核、锁定、归档、回执、导出、101 MiB 附件与撤权通过。未审批真实论文，未验证生产 NAS 新批次。

## 体验问题与下一步

1. 参考基础环境外观可选，实际必填，空值报错包含内部契约术语。建议默认选中当前基础环境并提供目录选择。
2. 环境申请表输入 numpy==1.26.4，浏览器发出的包名包含整个表达式，版本字段缺失。应支持常见 pip 写法，保留已有空格写法。
3. 区分单卡上限和临时授权的双重操作会增加审批步骤。建议在审批时直接显示阻挡原因并支持显式调整。
4. 学生可提需求，GET image-requests 返回 200，管理员环境接口返回 403。当前没有学生上传并启动 OCI 镜像的流程。建议先支持个人导入、兼容性检查、批准后按摘要绑定本人，再考虑共享。
