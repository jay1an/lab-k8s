# 开发与协作

仓库：`https://github.com/jay1an/lab-k8s.git`。默认协作分支为 `main`，现网版本及未完成事项以 [当前状态](docs/STATUS.md) 为准。

## 每人独立目录和分支

以 liuxin 为例，在自己的 Linux 账号下执行：

```bash
mkdir -p ~/projects
cd ~/projects
git clone https://github.com/jay1an/lab-k8s.git
git -C lab-k8s switch -c feature/liuxin-task
```

开始前更新 `main`，阅读当前 `AGENTS.md` 和任务相关契约。两位开发者分别使用自己的 checkout，避免在同一目录中切换分支或覆盖未提交文件。

```bash
git switch main
git pull --ff-only
git switch -c feature/short-task-name
# 完成修改和必要测试后，明确列出需要提交的文件。
git add path/to/changed-file
git commit -m "说明具体修改"
git push -u origin HEAD
```

通过 Pull Request 合入 `main`。首次提交者还需配置自己的 `git config user.name` 和 `git config user.email`，以及各自的 GitHub 写入凭据。
旧的 worker 分支保留各自基线；合流前核对分支来源，不能把未验收的产品标成已部署。

## 控制节点开发账号

管理员先用 `sudo adduser liuxin` 创建 Linux 账号并交互设置密码。需要 Kubernetes 开发权限时，在控制节点执行：

```bash
sudo python3 scripts/operations/setup-k8s-developer.py liuxin --admin-user jay1an
```

入口为已有账号生成独立 kubeconfig，默认有效期 78840 小时（约9年），并核对实际 API 身份。
已有 kubeconfig 保留，不覆盖。证书最终使用还受集群 CA 的有效期限制。

授权为：现有应用只读，可读节点和存储类等基础信息；自己的 `lab-dev-liuxin` 命名空间可编辑。
开发命名空间启用 restricted Pod 安全标准，CPU 请求总额4核、内存请求总额8GiB、GPU额度0。
脚本不添加 Linux sudo 权限，不授权现有业务命名空间的写入，不启动或重启任何工作区。

Linux 密码重设使用 `sudo passwd liuxin`；Kubernetes 证书与 Linux 密码相互独立。
GitHub 写入权限还需仓库所有者邀请其 GitHub 账号，GitHub 登录凭据由各开发者自行配置。

## 开发和验证

- 官方 Coder 使用成品版本；Lab Policy、Runtime、Storage、Resources 和 Portal 独立开发，按现有架构契约接线。
- Portal 位于 `web/lab-portal`，Node 版本要求见 `package.json`。安装依赖使用 `npm ci`；本机演示构建使用 `npm run build:demo`；正式构建必须提供项目要求的真实配置，不使用 fixture。
- 三个 Go 服务各有自己的 `go.mod`，工具链版本以各文件为准。在改动服务内运行相应目标测试；涉及数据库的集成测试使用隔离测试库，不使用真实业务库。
- Terraform 修改执行格式和对应的验证。功能验证只覆盖受影响范围，避免无关历史矩阵、全量 SHA 审计和重复下载。
- 提交时说明具体行为、验证结果与未完成项。生产上线与提交代码分开处理，不因合入 `main` 自动操作现有工作区或用户磁盘。

## 凭据和权限

- Linux 登录、Kubernetes 访问和门户登录是不同身份层。每位协作者使用自己的账号及 Kubernetes 凭据。
- `.kube/`、`.ssh/`、`.env`、实际 Secret、私钥、Token、数据库备份与个人文件不提交。
- `target/` 用于本机制品和现场证据。提交部署配置时使用 Secret 引用或明确的示例值。
- 本仓库历史中两处已复核的回环测试 CSRF 常量通过精确 `.gitleaksignore` 指纹登记；该文件不豁免新增凭据。

## 现场协作

- 先核对当前线上版本和运行工作区。现有工作区、个人盘、数据库、兼容路由须按具体任务范围处理。
- root、Kubernetes 写入、网络、存储和发布按已授权范围执行，不直接重跑历史操作包。
- 后续下载先复用缓存，再使用大陆可访问的可信镜像源；官方直连可用则直连，代理最后使用。下载总速率保持不超过 5 MB/s，并使用现有共享队列。
- Worker 任务须写清可并行部分和依赖顺序；用户未要求时不新建 worker，也不自动给其他会话发消息。
