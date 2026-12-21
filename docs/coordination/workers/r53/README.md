# R53 第一轮并行任务

用户希望学生自主选择基础镜像、安装依赖、重启继续用。功能优先，门户不增加提示墙。普通终端直接 pip install，python、pip、Notebook 指向同一个工作区环境。学生无需手动创建 venv、注册内核或设置代理。支持 Cloud 离线包和受管 Python 包源。当前只开放经管理员审核、按摘要固定的基座。自带镜像沿用既有申请审核流程，不给用户传任意镜像或特权运行的能力。

在各自原工作树原分支执行。先看 git status、git log，以及 /home/jay1an/coder/development 下 AGENTS.md、CONTRIBUTING.md、docs/STATUS.md、docs/reports/COORDINATOR-R53-BASELINE.md、docs/reports/COORDINATOR-R52-GPU.md 和本目录。中央产品基线 a48faac7。中央和他人工作树只读，不同步整树、不覆盖或提交既有改动。若本地模块落后，先核对差异，在自己的临时目录以 git archive a48faac7 导出的对应模块加本轮改动进行测试。必要的模块基线同步只限自己负责的干净路径，单独提交并标清，中央只挑功能提交。不要碰其他人的未跟踪测试。遇冲突报告具体路径。

四人并行，第一轮无需等人。只操作自己的候选和本地测试，不 sudo、不连真实集群、账号、数据库或 NAS，不对外发布，不下载大型镜像。修改范围以各自文件为准。交付实际代码、测试和 docs/reports/W编号-R53.md。功能和报告分别本地提交，回复提交号、复测命令、失败与未覆盖项、回退。统筹负责合流、实机及部署。

## 接口

- W1 使用 LAB_ENV_WORKSPACE_ID（可信 Coder 工作区 UUID）、LAB_ENV_IMAGE_DIGEST（实际 sha256: 加 64 位小写 hex）、可选 LAB_PYPI_URL（由运维注入的 HTTPS /simple/ 地址）。W3 提供该地址的服务和信任材料，W1 不把代理凭据写进 Home。W1 无网络时仍能建环境和使用已有包。
- W2 新增已登录只读 GET /api/v2/lab/platform/workspace-images，响应为 JSON 对象，items 是数组。每项包含字符串 template_slug、template_version_id、environment、label、pool，布尔 default、jupyter，字符串数组 gpu_type_ids 和正整数或零 max_gpu_cards。pool 取 cpu、gpu-standard、gpu-premium。CPU 对应空数组、0。唯一键为模板与 environment。label 是短中文名。无可用选项返回空数组，临时故障遵循现有错误协议。接口不授予配额。W4 用它生成 Coder 已有创建链接，参数名 param.environment，GPU 继续传 param.gpu_type_id 和 param.gpu_count；类型与额度仍以现有权威接口为准。W4 不改生成的 schema，W2 更新中央契约源和对应生成方法，合流时统筹核对。未上线该接口时兼容旧版，禁止故障时凭空显示可创建项。
- 代表值为 lab-cpu-small / cpu-dev-diagnostics-r26（CPU 通用）、lab-cpu-small / cpu-vscode-web-v4-145-2（CPU · VS Code）、lab-gpu-t4 / gpu-t4-pytorch-r33（GPU · PyTorch）。它们是测试样本，不是前端硬编码白名单。首轮不要求增加未验证的第三方镜像。
