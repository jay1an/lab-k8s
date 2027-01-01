# 开发与协作

[GitHub 仓库](https://github.com/jay1an/lab-k8s)默认协作分支为 `main`。交接时先读[当前状态](docs/STATUS.md)和[接手指南](docs/operations/HANDOVER.md)，核对当前任务约定的起点。中央集成分支、远端同名分支和线上发布可能处于不同提交。

## 每人独立目录和分支

首次在自己的 Linux 账号下准备开发目录时，先按任务选择起点。

- 常规开发从 `main` 开始。复查本轮交接时，克隆后用 `git switch --detach v1.1.0` 查看固定版本。要继续开发，切回 `main` 再按下方步骤更新和建分支。
- 接手未合入的改动时，将 `base` 换成任务指定的[集成分支](https://github.com/jay1an/lab-k8s/tree/integration/review-round6-closeout)。分支头可能包含尚未上线的代码。复查现网时对照[组件清单](scripts/operations/releases/README.md)和[当前状态](docs/STATUS.md)，核对实际运行版本。

```bash
base=main
mkdir -p ~/projects
cd ~/projects
git clone --branch "$base" https://github.com/jay1an/lab-k8s.git lab-k8s
cd lab-k8s
git status --short --branch
git log -1 --oneline
```

克隆后先在仓库目录检查代码和交接说明。这一步只需 Python 标准库，不读集群，也不会启动服务。

```bash
python3 -IB scripts/operations/labctl.py versions
python3 -IBu scripts/review/check.py --only docs
```

进入开发前，阅读当前 `AGENTS.md` 和任务相关契约。每人使用自己的 checkout，发起合并时核对目标分支。下列示例用于个人开发目录，接手中央工作树时保留原分支及他人改动。

```bash
git pull --ff-only
git switch -c feature/short-task-name
# 完成修改和必要测试后，明确列出需要提交的文件。
git add path/to/changed-file
git commit -m "说明具体修改"
git push -u origin HEAD
```

常规开发通过 Pull Request 合入 `main`。基于集成分支的改动先回到该分支，避免把整个未发布版本带入个人的合并请求。首次提交者还需配置自己的 `git config user.name` 和 `git config user.email`，以及各自的 GitHub 写入凭据。
合流前核对基线和分支来源，区分源码已提交、联调通过与现网发布。

## 控制节点开发账号

在个人电脑开发和执行本地测试无需集群权限。确实需要接入开发命名空间时，由管理员按成员和期限办理。GitHub、Linux 和 Kubernetes 是分开管理的三种权限。

[开发账号工具](scripts/operations/setup-k8s-developer.py)面向已有 Linux 账号，为对应成员创建独立 kubeconfig，并核对实际 API 身份。已有 kubeconfig 会保留。脚本的默认有效期较长，使用前查阅 `--validity-hours` 并核对实际授权期限。证书还受集群 CA 有效期限制。

成员可查看现有应用、节点和存储类，在自己的 `lab-dev-用户名` 命名空间编辑。开发命名空间启用 restricted Pod 安全标准，CPU 请求总额 4 核、内存请求总额 8 GiB、GPU 额度 0。此工具不会赋予 Linux sudo 权限或重启已有工作区。

## 开发和验证

从[本地验证](scripts/review/README.md)选择受影响的组件。在仓库根目录运行，无需 Kubernetes、管理员权限或真实账号。首次使用先按指南创建并激活环境，安装[最小依赖](scripts/review/requirements-ops.txt)。仅查文档可直接运行 `python3 -IBu scripts/review/check.py --only docs`。

```bash
python3 -IBu scripts/review/check.py --only docs ops
python3 -IBu scripts/review/check.py --only portal http --browser
python3 -IBu scripts/review/check.py --only policy runtime student --race
```

第一条检查交接资料和运维工具逻辑，第二条验证门户和独立测试环境，第三条验证服务和新生开通。可以给命令加 `--preflight` 先检查依赖。提交前对照[提交说明](.github/pull_request_template.md)写明已验证的场景和发布范围。

- 官方 Coder 使用成品版本。Lab Policy、Runtime、Storage、Resources 和 Portal 独立开发，按现有架构契约接线。
- Portal 位于 `web/lab-portal`，Node 版本要求见 `package.json`。安装依赖使用 `npm ci`。本机演示构建使用 `npm run build:demo`。正式构建必须提供项目要求的真实配置，不使用 fixture。
- 各 Go 服务有独立的 `go.mod`。Policy 和 Runtime 同时引用仓库内的[训练硬件模块](services/training-hardware/catalog.json)。Runtime 和 Resources 共用[资源计算](services/resource-accounting/README.md)。请保留同级目录结构。工具链版本以各文件为准。在改动服务内运行相应目标测试。涉及数据库的集成测试使用隔离测试库，不使用真实业务库。
- Terraform 修改执行格式和对应的验证。功能验证只覆盖受影响范围，避免无关历史矩阵、全量 SHA 审计和重复下载。
- 提交时说明具体行为、验证结果与未完成项。生产上线与提交代码分开处理，不因合入 `main` 自动操作现有工作区或用户磁盘。

## 凭据和权限

- Linux 登录、Kubernetes 访问和门户登录是不同身份层。每位协作者使用自己的账号及 Kubernetes 凭据。
- `.kube/`、`.ssh/`、`.env`、实际 Secret、私钥、Token、数据库备份与个人文件不提交。
- `target/` 用于本机制品和现场证据。提交部署配置时使用 Secret 引用或明确的示例值。
- [扫描例外](.gitleaksignore)按历史提交、路径、规则和行号精确登记。历史例外包括回环测试常量、测试卷与离线分词器的文件摘要，以及两处发布版本比较表达式。先核实原文和用途，不能按目录或规则整体忽略。

## 现场协作

- 先核对当前线上版本和运行工作区。现有工作区、个人盘、数据库、兼容路由须按具体任务范围处理。
- root、Kubernetes 写入、网络、存储和发布按已授权范围执行，不直接重跑历史操作包。
- 后续下载先复用缓存，再使用大陆可访问的可信镜像源。官方直连可用则直连，代理最后使用。下载总速率保持不超过 5 MB/s，并使用现有共享队列。
- Worker 任务须写清可并行部分和依赖顺序。用户未要求时不新建 worker，也不自动给其他会话发消息。
