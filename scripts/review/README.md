# 在本地验证改动

在仓库根目录执行。`check.py` 使用本机临时目录和独立 PostgreSQL。常规检查模拟 Coder 和 Kubernetes，单独选择 `accounts` 时运行本地 Keycloak 与 Coder。它不会连接实验室账号、申请显卡、改写 NAS 或发布服务。检查运行中环境请使用[只读巡检](../operations/README.md)。

## 先跑最小检查

仅核对文档和版本用 `python3 -IBu scripts/review/check.py --only docs`。这一步只用标准库。运维逻辑还需要 [Requests、PyYAML、Jinja2 和 cryptography](requirements-ops.txt)，以及可执行的 `openssl`。在能通过 `venv` 自带的 `ensurepip` 初始化安装工具的开发机上，新建独立环境后保留激活状态。

```bash
python3 -m venv target/review-env
. target/review-env/bin/activate
python -m pip install -r scripts/review/requirements-ops.txt
python -IBu scripts/review/check.py --only docs ops
```

已有独立环境时可以复用。离线安装可给 `pip install` 加 `--no-index --find-links /path/to/wheels`，使用与机器和 Python 版本匹配的本地包。检查器不会自动安装或下载。缺少依赖时，按提示在同一环境补齐。

系统提示 `ensurepip is not available` 时，使用[离线安装](#离线准备-python-依赖)。

默认使用 Linux 普通用户。完整验证在 Python 3.12、Go 1.26、Node.js 22.20、PostgreSQL 16、PHP 8.3 CLI 上通过。Go 竞态检查另需 C 编译器。浏览器测试使用 Linux 版 Chromium。

## 开始前检查工具

给实际命令加 `--preflight` 即可核对本机环境。例如

```bash
python3 -IBu scripts/review/check.py --preflight --only docs ops
python3 -IBu scripts/review/check.py --preflight --only portal http --browser
python3 -IBu scripts/review/check.py --preflight --full
```

[预检](local/toolchain.py)按所选范围核对模块能否导入、外部程序能否执行、Node.js 版本、Go 离线依赖和必要的 PHP 扩展。选择网盘实测时还会校验 Nextcloud 安装包。通过仅表示具备这些前提，预检不会启动服务或执行测试。加 `--committed` 时会从本机缓存向临时目录安装所需的 npm 包，适合核实交接环境是否齐备。

本地检查用独立的用户目录，保留 Go 模块和 npm 的离线依赖缓存位置。开发机不需要运维账号的 `.kube`、`.ssh` 或登录配置。不要在原运维目录中运行未经审查的外部代码。

## 按改动选择范围

| `--only` 参数 | 覆盖的行为 | 依赖 |
| --- | --- | --- |
| `docs` | 当前入口文档的相对路径、文件与发布记录 | Python |
| `ops` | 健康判断、发布顺序、CPU/GPU 模板离线构建与参数比对、成员服务挂载与登录范围、个人盘归属、旧副本检查、文件归位、工作区读取续期、个人网盘换证和撤权 | [最小依赖](requirements-ops.txt) 和 OpenSSL |
| `accounts` | 单独选用。隔离建号、统一登录、调整权限、忙碌拦截、毕业保留和[权限回执核对](local/student_delivery.py) | jsonschema、PyYAML、Go、PG、Node.js、浏览器依赖和下述三个本地程序 |
| `portal` | API 类型、主题对比度、TypeScript、组件和页面。加 `--browser` 测试账号开通、[双标签退出](local/browser/logout.cjs)、工作区创建、镜像上传、训练记录与申请往返 | Node.js ≥ 22.12、前端依赖 |
| `http` | 真实 Policy、Resources、网页 API 客户端的正常及部分数据源失败场景 | Python 的 jsonschema 和 PyYAML、Go、PG、前端依赖 |
| `student` | 工作区命令、[实时用量及 Notebook 输出](../../deploy/workspace-observability-r31/README-monitor.md)、开通、个人盘、两次 CPU 启停与跨进程计费核对 | Python、Go、PG |
| `policy` | 身份、授权、事务、训练、存储、[个人镜像联调](r57/pipeline.py)。同时选 `runtime` 会验证[扩容](../../contracts/training-hardware.md#新增型号或环境) | Go、PG |
| `runtime`、`resources` | 控制器、准入、资源观测和[共用资源计算](../../services/resource-accounting/README.md)，各自先用 `gofmt -l` 校验排版，再运行 `go vet`。`runtime` 同时覆盖训练副本、输入目录、设备核对及启动命令 | Go、Python 和 packaging |
| `storage` | 存储执行器和模拟后端 | Python |
| `exchange` | 个人项目、只读结果和实验盘的上传、原子替换、时间戳、撤权和挂载检查，支持 `--race` | Go、Requests 和 PyYAML |
| `cloud` | 文件夹选择、公共库、论文页面和归档接收器 | PHP CLI、Node.js、Python，`--nextcloud` 另用网盘安装包、Go、requests 和 cryptography |
| `paper-roles` | 单独选用。学生、导师、管理员角色，退回、审核、冲突和导出 | PHP CLI、网盘安装包、Node.js、浏览器依赖和 requests |

完整的 [Python 依赖](requirements.txt) 包含最小依赖、JSON Schema 和训练参数解析。在上面激活的环境中按需准备其余工具。以下命令适用于已配置可信软件源或已有本机缓存的开发机，联网前按[协作约定](../../CONTRIBUTING.md)安排下载。中央目录的共享缓存可直接复用。

```bash
npm ci --prefix web/lab-portal
npm ci --prefix scripts/review/local/browser --ignore-scripts
python -m pip install -r scripts/review/requirements.txt
python -m pip check
for module in services/resource-accounting services/training-hardware services/lab-policy services/lab-runtime services/lab-resources deploy/coder-candidate/r50/cloud; do
  (cd "$module" && go mod download) || break
done
```

未激活环境时，以下命令中的 `python3` 改用 `target/review-env/bin/python`。`-I` 不加载用户级 site-packages。依赖备好后，验证器默认关闭 Go 和 npm 联网下载。`--browser` 和 `accounts` 各自需要浏览器依赖。

```bash
python3 -IBu scripts/review/check.py --only portal --browser
python3 -IBu scripts/review/check.py --only portal http --browser
python3 -IBu scripts/review/check.py --only policy runtime student --race
python3 -IBu scripts/review/check.py --only storage exchange cloud
python3 -IBu scripts/review/check.py --browser --race
```

默认运行日常组，另有 `accounts` 和 `paper-roles` 两组需要单独选择。`--full` 一次运行所有组并启用浏览器、Go 竞态和 Nextcloud 验证。每次输出 `target/local-check-*/` 路径，每组一个日志。看到 `PASS selected local checks` 后核对实际组名。`portal` 跳过的两组真实 HTTP 测试由 `http` 在服务启动后执行，另测观测服务降级，程序会核对测试总数及跳过数。

只改门户交互时，`--only portal --browser` 无需数据库。它按正式功能配置打包到临时目录。浏览器只读取本地资源，接口响应来自[新建账号](r77/ui.cjs)、[学生权限与毕业](r79/ui.cjs)、[学生开通](r71/onboarding.cjs)和[工作区](r71/workspace.cjs)场景。检查目录包含各场景日志和明暗主题截图。覆盖纯数字学号、长账号和多行粘贴、老师、创建回执丢失后的重试、重置密码、等待审批、返回表单、显卡余量变化和账号切换。需要验证服务端行为时加上 `http`。

## 学生权限与毕业

`python3 -IBu scripts/review/r57/pipeline.py` 可单独验证个人镜像。会启动临时 PostgreSQL、仅本机可访问的镜像服务、Policy 测试服务器和真实检查进程。使用生成的多分片 OCI 包，在两个模拟节点验证提交、审批、准备、可见范围、工作区准入和撤销。第二台机器缺少正确摘要、配置或镜像引用时必须拒绝。测试不会操作容器服务、运行包内代码或联络集群。传入 `--race` 可同时检查 Go 并发访问。旧的 R57 源码改写脚本保存在 Git 历史中。

`python3 -IBu scripts/review/r79/lifecycle.py` 使用隔离的统一登录、Coder 和 Policy，验证导师选择、并发登录、GPU 额度、运行中拦截、停用回执和卷保留。`--only ops` 包含[队列和安装包检查](r79/test_delivery.py)。[现场回读](r79/readback.cjs)仅供 01 已获授权的正式验收使用，见[维护说明](../operations/r79/README.md)。不要在正式环境重放已毕业测试账号的流程。

## 临时身份服务与首次登录

[建号联调](r77/integration.py)会临时启动真实 Keycloak、Coder、Policy、PostgreSQL 和浏览器。使用全新的登录域、数据库和临时密码，不复用管理员凭据。`--cloud` 同时创建临时 Nextcloud，使用与正式入口一致的师生组映射。身份服务和网盘仅监听本机回环地址。开发用 PHP 服务没有 TLS，允许本机 HTTP 的配置只存在于可丢弃的安装目录内。

```bash
python3 -IBu scripts/review/check.py --only accounts --nextcloud
```

这条命令会运行 [`r77/integration.py --cloud`](r77/integration.py)。它为同一名模拟学生打开两个独立的浏览器会话，退出第一个后，分别检查网盘返回 401 和 200。它还验证登录通知地址的开通、撤销与重新开通。只运行 `--only accounts` 时不启动网盘。

- 依赖本地安装包与浏览器，详见[程序路径](r77/services.py)。默认从 `target/review-round6-joint/auth5-inputs/unpacked/` 读取 `jdk-25.0.5.0.2+1` 与 `keycloak-26.8.2`，从 `../snapshot-2026-11-13/server/coder-2.38.7/binaries/coder` 启动测试 Coder。数据库、Go、浏览器依赖见上文。
- `--cloud` 另需下节的 PHP 和 Nextcloud 安装包，以及 `LAB_TEST_USER_OIDC` 指向的 `user_oidc` 8.13.0 安装包。控制机有缓存时使用[默认路径和校验值](r77/cloud.py)。只使用本地包，不依赖线上数据。去掉此选项可单独验证门户入口。
- 可追加 `--portal-dist` 和本机构建的门户 `dist` 目录。[浏览器](r77/submit.cjs)将用临时管理员实际登录，只填写学号和初始密码，经真实 HTTP 接口创建第一名学生。仅静态页面和资源走本地文件。脚本只接受本机回环地址，不记录表单内容。 联调会比对管理员在会话、列表和详情的身份，验证网盘优先登录、并发首次登录和重置后的归属。
- 预期 4 个独立成员，只有两个开通学生产生建盘任务。登录前重置老师密码，首次关联后重置一名学生密码，再次登录必须仍为同一成员。每次并发读取 6 次门户身份。这里只创建测试数据库中的任务，真实存储控制器与卷的验收独立进行。

## 在临时网盘里验证个人目录和论文归档

默认的 `cloud` 快速检查覆盖目录选择器、公共库、论文路由和上传队列，含多文件并发、断点恢复、错选文件和版本切换。`portal` 检查复用 TypeScript 校验论文前端，Nextcloud 上线时无需 npm 构建。追加 `--nextcloud` 后会启动独立 Nextcloud，退出时清理临时数据库和文件。

- [个人盘挂载](r76/mounts.php)使用真实的存储构造器、目录提供程序和移除事件。验证默认关闭、本人可见、同学不可见、只读结果、撤回授权与同名重建。测试只读写临时实例内的挂载元数据，文件传输和 GPU 任务另见下方实机验收。
- [论文流程](local/paper_flow.py)使用学生、同学、两位导师和管理员的临时身份，走完导入、续传、撤回、改派、退回、缺件重试、审核、归档、回执、ZIP 和表格导出。使用临时 SQLite，不连接正式用户、数据库、NAS 或备份。

准备好 Python 的 Requests、PHP 8.3 CLI（含 SQLite、mbstring、XML、curl、zip、gd、intl 等 Nextcloud 依赖）和离线安装包。将 `nextcloud-34.0.6.tar.bz2` 放到 `target/tools/`，或用 `LAB_TEST_NEXTCLOUD` 指向已有文件。[测试实例](local/cloud_instance.py)核对摘要后才会解包，使用独立 SQLite，监听本机临时端口。

```bash
python3 -IBu scripts/review/check.py --only cloud --nextcloud --browser
```

需要检查师生等待、混合上传、退回与补交、失联核对、结束送审、改派、同名导师、管理员导出和多标签冲突时，运行 `python3 -IBu scripts/review/check.py --only paper-roles`。它单独启动本地 Nextcloud 和 Chromium，使用临时账号与只读测试集，不需要旧版本的 Git 历史或运维账号。可加 `--committed` 在空目录复验提交版。

跨版本发布额外运行 `python3 -IBu scripts/review/cloud_transition.py`。它从本地 Git 读取候选、上一版和固定的历史版本，比对候选文件，在临时网盘上检查旧表单保存、年份筛选、分片续传、页面缓存、回退时继续编辑和复审对照。也会验证 v1.0.0 的旧上传、旧表单和回退版归档接收器。需要完整历史，和 `--committed` 空目录检查分开运行。01 已安装版本的核对方法见[归档接收器更新](../../docs/operations/RUNBOOK.md#01-归档接收器更新)。

上面的 `cloud` 组去掉 `--browser` 可跳过三个宽度的界面验证。保留它会实际登录临时账号，核对详情对齐、保存、子目录上传、移动、删除保护、送审、撤回以及刷新后找回附件。桌面用第二个标签页验证版本冲突，再模拟分片写入后丢失回应，换一个无本地记录的浏览器恢复进度，校验后续字节和完整文件。截图与日志一起保存在本次检查目录。仅需日常组和临时网盘时可用 `python3 -IBu scripts/review/check.py --browser --race --nextcloud`。

## 验证运维包

在包含发布历史的 Git 仓库中运行 `python3 -IBu scripts/review/service_builds.py`。它按[后端清单](../operations/releases/README.md)和[显卡遥测清单](../operations/r72/hardware.py)重建当前的 Policy、Runtime、资源读取程序、显卡采集器，以及 Policy、Runtime 和资源读取程序各自上一个不同的版本。连续更新同一服务时也会检查另一服务的回退程序。每个程序的完整摘要必须和对应清单相同。全部在临时目录进行，不使用试点账号、集群配置或现成的发布程序。01 的[服务发布与本地核对](../../docs/operations/RUNBOOK.md#01-构建与恢复)共用数据盘上的 Go 编译缓存，临时目录相互隔离。

- 这项检查需要完整的发布提交和离线 Go 依赖，单独在原 Git 仓库运行。`check.py --committed` 交给子进程的是解压后的源码，没有历史提交。
- 01 优先用仓库外层的 `tools/go/bin/go`。其他开发机可用 `PATH` 中的同版 Go。当前已在 Go 1.26.10 下复现。编译目标固定为 Linux amd64，忽略终端和用户设置中的额外编译选项。
- 缺少提交时核对起点和克隆深度。摘要不符时先查 Go 版本及依赖，再查清单指向的提交。保留原件，不要用本机的新摘要改写版本清单。

`python3 -IBu scripts/review/r79/package.py` 从 Git 提交和本地 Go 缓存重建两个网盘程序，使用与中央服务相同的[静态编译设置](../operations/release_bundle.py)，检查发布包里的账号模块、训练授权、首次建盘和两套挂载。加 `--pinned` 时改用发布清单中的提交和清单摘要，两个值都需匹配。临时目录没有运维凭据。`--only accounts` 还会在隔离的 Coder 主实例和维护实例之间交叉核对停用、只读凭据和维护退出。详见[账号交接](../../docs/operations/OPERATOR.md)。

## 交接前从空目录复验

```bash
python3 -IBu scripts/review/check.py --committed --full
```

`--committed` 使用当前 Git 的 `HEAD`，未提交的改动不会进入验收。先提交到本地分支即可，无须推送。它会把提交解到空目录，按锁文件从本机 npm 缓存安装所需依赖，在新的进程中运行这份代码自己的检查。原目录里的 `node_modules`、脚本生成物和测试数据不会复制进去。日志与截图回收到 `target/committed-*/`。依赖缺失时按上方准备步骤补齐缓存。也可把范围缩到 `--committed --only docs ops`。

同一目录的 `summary.json` 记录实际解出的 Git 提交、所选组、附加选项、开始时间和耗时。`passed` 只表示记录中选中的检查全部结束且通过。`failed` 表示出错，`interrupted` 表示中断，`incomplete` 可能仍在运行或来不及写完。只加 `--preflight` 检查环境时不生成验收记录。摘要保存在本机，不作为生产发布凭据。

取消时按一次 Ctrl+C，或向本次 `check.py` 发送 `SIGTERM`。验证器会通知正在跑的测试收尾，给临时数据库和网盘留出退出时间。请等命令返回。使用 `--committed` 时，内层检查也会核对启动进程，若外层意外退出，停止当前测试并取消后续步骤。断电、强制终止和重复发送信号仍可能留下临时目录。核对 `summary.json`、日志中的目录和仍在使用它的进程，只处理属于本次测试的残留。

## 生成交接包

在干净的源码提交上运行 `python3 -IBu scripts/review/check.py --committed --full`，保留输出的 `target/committed-…` 目录。下列命令使用这一轮的测试截图、结果和本地依赖，不需要访问真实站点。把 `RUN` 改为刚才的目录。已有的目标文件会保留。

在独立 Python 环境中安装[打包依赖](handbook/linux-cp312.lock)。其中 fonttools 和 pypdf 只在生成手册时需要。离线包目录要与清单逐项对应，勿与其他下载混放。没有 pip 时先用[离线准备](#离线准备-python-依赖)创建环境。

```bash
RUN=target/committed-示例
python -m pip install --no-index --only-binary=:all: --require-hashes \
  --find-links target/review-wheels -r scripts/review/handbook/linux-cp312.lock
python -IBu scripts/review/package_handover.py \
  --evidence "$RUN" --wheels target/review-wheels \
  --output target/lab-handover.zip
```

- [打包入口](package_handover.py)要求完整通过的当前提交。验收结果中的 `screenshots.json` 记录本次独立环境生成的截图摘要。只打包[预览场景](handbook/scenes.json)和[手册](handbook/pages.json)明确使用的图片。缩小验收范围、换图、修改打包代码或切换提交后，需要重新核对。
- 使用[指定的离线版本](handbook/linux-cp312.lock)，对应 CPython 3.12、Linux x86-64、glibc 2.34 或以上。优先复用可信缓存。补包时在相同架构的开发机按[下载约定](../../CONTRIBUTING.md#现场协作)执行 `python -m pip download --require-hashes --only-binary=:all: --dest target/review-wheels -r scripts/review/handbook/linux-cp312.lock`。更新依赖后同时检查 [requirements.txt](requirements.txt) 并在空环境验证安装。
- [浏览器验收](handbook/verify.cjs)逐项点击手册目录，核对不同屏宽下的标题位置和打印布局。[PDF 核对](handbook/printing.py)只在临时字体副本中去掉同一字形的部首别名，逐页验证中文搜索、标题、页数和入口链接。原字体、网盘与门户保持原样。
- 学生手册包含多卡排队、断点续训和取回结果。导师手册介绍论文送审与归档。管理员手册包含账号办理、GPU 历史和导出论文。离线预览和每本 HTML 手册均可单独打开，点击站点链接才会联网。
- 保留程序打印的 ZIP 摘要。接收方先从可信维护者核对摘要，再解压并运行 `sha256sum --check --strict SHA256SUMS`。只向相应读者提供学生、导师或管理员手册，完整包留给维护者。不要把本地原始验收目录对外分发。

## 离线准备 Python 依赖

Linux 开发机缺少 `pip` 或 `ensurepip`，但有 Python 3.12、`venv` 和 OpenSSL 时，可以用本地安装包创建独立环境。已经有可用环境就直接[预检](#开始前检查工具)。以下步骤仅补齐 Python 依赖，浏览器、Go、数据库等按各组说明准备。

在可信、同架构且 Python 版本一致的电脑上，使用现有开发环境准备一份新的 `review-wheels` 目录。按[开发下载约定](../../CONTRIBUTING.md#现场协作)复用缓存。交接时只提供此目录和校验信息，不要复制整个 `target`、用户配置或开发环境。

```bash
python -m pip download --only-binary=:all: --dest target/review-wheels pip -r scripts/review/requirements.txt
(cd target/review-wheels && sha256sum *.whl > SHA256SUMS)
```

接收方核对来源和包的摘要。若收到本次交接的 `lab-review-cp312-linux-amd64.zip`，它适用于 CPython 3.12、Linux x86-64 和 glibc 2.34 以上，已在 Ubuntu 24.04 测试。把压缩包放到本机空的 `target/` 目录，运行 `python3 -Im zipfile -e target/lab-review-cp312-linux-amd64.zip target`。已直接拿到目录的同学将它放在 `target/review-wheels` 即可。

在仓库根目录执行以下整段。`PYTHONPATH` 仅用于启动已核对的安装包。命令只安装到新的本地环境，已有 `target/review-env` 时会停止。若先前运行 `venv` 失败留有未完成目录，可将 `envdir` 改为新的目录并同步更换下方激活路径。

```bash
(
  set -eu
  envdir=target/review-env
  wheels="$PWD/target/review-wheels"
  test ! -e "$envdir" || { echo "请复用已有的 $envdir 或另选空目录"; exit 1; }
  (cd "$wheels" && sha256sum --check --strict SHA256SUMS)
  set -- "$wheels"/pip-*.whl
  test "$#" -eq 1 && test -f "$1" || { echo "需要一份 pip 安装包"; exit 1; }
  python3 -IB -m venv --without-pip "$envdir"
  PYTHONPATH="$1" python3 -sPB -m pip --isolated --python "$envdir" install \
    --no-index --find-links "$wheels" --only-binary=:all: pip -r scripts/review/requirements.txt
  "$envdir/bin/python" -IB -m pip check
)
```

确认依赖检查通过，再激活本次环境。

```bash
. target/review-env/bin/activate
python -IBu scripts/review/check.py --only docs ops
```

## 独立账号联调

`accounts` 组使用 Chromium 验证登录和首次改密，可用 `--only accounts` 单独选择。先安装上表的浏览器依赖。准备未配置过的 Keycloak 26.8.2 发行目录、测试 JDK 和 Coder 2.38.7 可执行文件。设置 `LAB_TEST_KEYCLOAK`（包含 `bin/kc.sh` 的目录）、`LAB_TEST_JDK`（包含 `bin/java` 的目录）和 `LAB_TEST_CODER`（程序本身）。中央目录可沿用原缓存。环境只传程序路径，使用临时数据库、一次性凭据和回环地址。不要指向正在服务的 Keycloak 目录。

同时验证 `accounts` 和 `cloud --nextcloud` 时（含 `--full`），还要将 `user_oidc` 8.13.0 原始安装包放在 `target/tools/user_oidc-8.13.0.tar.gz`，或通过 `LAB_TEST_USER_OIDC` 指定文件。预检和解压时都会核对摘要。隔离账号先从网盘登录，再进入 Coder 与门户，覆盖导师首次登录前改名、学生绑定后补录、保存中断重试以及原个人目录复用。只跑 `accounts` 时直接从 Coder 登录，无需网盘安装包。

```bash
python3 -IBu scripts/review/check.py --only accounts
python3 -IBu scripts/review/check.py --committed --only accounts
```

[账号用例](r79/lifecycle.py)请求临时 Policy、Keycloak 与 Coder。用户目录和登录是真实本地进程，磁盘和权限交付回执由测试生成，不操作集群。每次退出清理临时服务。

### 浏览器字体

浏览器优先用 `LAB_TEST_CJK_FONT` 指定的本地中文字体，否则复用已核验 Nextcloud 安装包中的 Noto Sans SC。仅测门户且缺少该安装包时使用系统字体。浏览器会实际比较中文字形，出现缺字提示时不要据此判断页面排版。字体和缓存仅在临时目录使用，退出即清理。

## 临时文件与控制节点

一般电脑使用系统临时目录。在 `lab-control-01` 上，为降低与 etcd 的磁盘竞争，[临时目录选择](local/scratch.py)会优先使用已有独立挂载 `/data/lab-assets` 下的私有子目录。仅当当前用户是目录属主、空间充足且未显式指定临时目录时生效。临时 PostgreSQL 只有本地套接字仍在 `/tmp`。

验收目录选在上述数据盘时，Go 的编译结果复用 `/data/lab-assets/.lab-review-go-build`，首次编译较慢。目录须由当前用户持有、权限为 `0700` 且在同一设备上。`GOCACHE`、`XDG_CACHE_HOME` 或显式指定的临时目录优先。其他机器继续沿用本机设置。这个选择只影响验收进程，旧缓存、Go 模块和 npm 依赖保持原位。

临时 PostgreSQL 和 Nextcloud 会频繁同步写入小文件。仅在 01 且余量足够时，测试数据使用内存目录。PostgreSQL 要求 `/dev/shm` 至少可用 2 GiB，主机与进程组各余 6 GiB。Nextcloud 还要解压应用和暂存文件，对应门槛为 4 GiB 和 8 GiB。编译产物仍放在磁盘上。无法确认余量时使用普通临时目录。退出后回收临时目录，保留检查日志和截图。勿把正式数据放在这些位置。

01 的[工作区镜像](../../deploy/workspace-images/README.md)和 `r50/control-build.sh`、`r50/build-dav.sh`、`scripts/operations/r55/build.sh` 要求数据盘独立挂载且有余量。临时构建库在退出时清理，新产物写到 `/data/lab-assets/offline-builds/generated`。需要旧版本时先查[历史产物](../../docs/operations/RUNBOOK.md#01-构建与恢复)。不要把旧链接当作输出目录。

## 交互预览

```bash
python3 -IBu scripts/review/r5-cross-service.py --serve --port 4186
```

出现 `REVIEW_PORTAL_READY` 后在本机打开 `http://127.0.0.1:4186/lab/?token=member`。用另一浏览器配置文件或隐私窗口打开 `http://127.0.0.1:4186/lab/?token=admin`。两个窗口共用该临时库，彼此隔离浏览器会话。用 Ctrl+C 停止。

- 预览只绑定回环地址，使用合成身份。请勿对外转发端口。命令名中的 R5 是历史名称，`--isolated` 已是默认行为。
- `http --browser` 使用独立的数据库、Policy 和资源服务。学生提交训练时，父进程模拟 Runtime 的准备、分派和退出回报。浏览器同时核对[旧撤销弹窗失效、指定任务停止](local/browser/approvals.cjs)及 320、390 和 1360 像素宽度的筛选布局。没有调用实际显卡或工作区。
- 开通个人盘的浏览器场景止于“正在准备个人盘”，本地预览没有真实控制器和磁盘。`student` 用独立数据验证初始化回执，再用真实控制器代码和模拟 Kubernetes 验证建工作区、额度占用、停机、释放及重启。
- `target/lab-cross-*/` 留存本机日志、测试报告及可选截图。临时数据库随进程退出清理。日志不入库。

## 路径与常见错误

- 找不到 PostgreSQL 时，确认 `pg_config --bindir` 指向含 `initdb`、`postgres`、`psql` 的目录，或设置 `LAB_TEST_PG_BIN`。独立解包的 PostgreSQL 可同时指定 `LAB_TEST_PG_LIB`。不需要现有数据库地址。
- 找不到 PHP 时，设置 `LAB_TEST_PHP` 指向本机可执行文件。缺浏览器依赖时安装本页第二个 npm 项目，已有离线依赖也可用 `LAB_BROWSER_DEPS` 指向包含 `node_modules` 的目录。
- 模块缺失时，检查本机 Go 版本、模块缓存和 `go.sum`。入口优先使用仓库外层 `tools` 中已有的 Go 和 Node.js，找不到时使用系统路径。
- 临时目录禁止执行、端口被占或磁盘满会影响本地验证。排查运行日志，勿切向正式数据库或使用 root 启动测试。

## 现网管理员页面只读检查

在控制机上使用已有授权验收身份。以下检查会产生登录记录，不保存截图，不提交建号、改密或额度变更。

```bash
python3 -IBu scripts/review/r59/portal.py --user admin --pages members useredit gpuusage --widths 390 1360 --strict --no-screens
```

[浏览器检查](r59/portal.cjs)验证师生表单、账号状态筛选和搜索，按所选验收账号的 UUID 读取详情，比对表单显示的 GiB 数与当前字节额度。检查只读显示是否正确。磁盘绑定、实际容量及备份请另做[存储巡检](../operations/README.md)。

[GPU 用量只读检查](r59/gpu-overview.cjs)使用真实管理员会话，查看逐卡实况、验收身份账单和排除选项，再切换四种历史粒度并选择有记录的时段。不会启动训练。运行 `check.py --only portal --browser` 可在隔离页面检查[实况和月报](local/browser/gpu-overview.cjs)及[趋势和占卡明细](local/browser/gpu-history.cjs)，覆盖双卡、低负载、缺测、跨月和窄屏。合成场景和现网证据应分别记录。

## 真机训练验收

[Qwen 中文微调验收](live_gpu/qwen/README.md)单独说明如何准备离线权重、比较单机与双机、在另一项任务中续训和核对账单。只想复查结果可直接看[实测报告](../../docs/reports/COORDINATOR-R283-REVIEW.md)，无需申请显卡。

**复查已有结果**。在控制机使用[验收账号](live_gpu/accept.py)的保留回执。会登录服务、检查授权和读取结果文件，不审批、不新建任务。两种张数的记录相互独立。

```bash
python3 -IBu scripts/review/live_gpu/accept.py verify --cards 1
python3 -IBu scripts/review/live_gpu/accept.py verify --cards 2
```

**安排新试点**。先确认所需显卡空闲以及有授权的验收时段。`check` 仅检查现网条件和页面。`start` 会通过浏览器申请，管理员接口批准，再启动真实训练。中断时用 `resume` 继续已有试点。保留 `target/live-gpu` 的回执。已有记录不要再次启动。日常改动先用隔离的[审批流程](local/browser/approvals.cjs)和[训练页面](r83/training.cjs)回归。

**核对模拟积分**。在同一命令加 `--credits`，使用单独的回执。脚本会核对本人账单中该任务恰好出现一次，计量等于训练容器秒数乘以卡数，剩余预留已释放。以下命令只复查已有结果，不能对原有早期示例补算积分。

```bash
python3 -IBu scripts/review/live_gpu/accept.py verify --cards 1 --credits
python3 -IBu scripts/review/live_gpu/accept.py verify --cards 2 --credits
```

**分片目录续训**。在 [trainer_directory.py](live_gpu/trainer_directory.py) 上选未用过的 `--attempt N`，顺序执行 `prepare`、`initial`、`continue`、`cleanup` 和 `removed`。在专用账号跑两次单卡任务。[小型 PyTorch 脚本](live_gpu/examples/train_directory.py)按 Trainer 命名约定保存两片权重、索引、轮次、优化器和调度器。先对第 19 步的缺片目录验证 `checkpoint_invalid`，同一份授权改选第 20 步的完整目录，使用 `--resume_from_checkpoint` 继续到第 40 步。网盘独立回读并核对整个目录摘要。此测试不依赖 Transformers。

**单卡和同机双卡的历史续训**。在 [accept.py](live_gpu/accept.py) 上使用未占用的 `--attempt N`，同时指定 `--cards 1 --credits` 或 `--cards 2 --credits`。先执行 `start`，保留原回执。追加 `--continuation` 依次执行 `check`、`start`、`verify`、`cleanup`。核对 20 到 21 轮的衔接、两次单次授权、各自的模拟积分、两份检查点和原权重。`resume` 子命令只负责接管尚未结束的验收，不会发起第二轮训练。

**双机四卡**。以下验收程序针对当前两台 T4，使用同一专用验收账号、互斥锁和受限目录。运行前先用 [distributed.py](live_gpu/distributed.py) 的 `check` 核实两机均空闲、账号没有任务或授权，且原始 1 核、2 GiB 上限不足时门户不会发出四卡申请。

- `start` 通过管理员接口临时将验收账号的 CPU 和内存调整为 2 核、4 GiB。学生从页面申请并运行示例。`start --cancel` 使用独立回执，在确认两台同时运行后取消。每次仅一份 5 分钟训练授权。结束后核对每台独立时长、模拟积分、组内网络策略和两个 Job 的清退、原始账号与命名空间额度。`verify` 和 `verify --cancel` 使用已有回执复核。
- [distributed_project.py](live_gpu/distributed_project.py) 的 `prepare` 新建验收专用项目和独立样本。`start` 使用学生与管理员两个页面完成申请、审批和运行。四个进程各读两行样本，只有全局主进程写 `outputs/score.json`。`verify` 比对脚本、配置、只读输入和结果。`cleanup` 逐项核实专用文件后，使用临时 CPU 工作区清理。`removed` 检查三个目录均已消失。保留审批、任务和积分记录。
- 验证模型分片时，在上述项目的每一步都加 `--fsdp --attempt N`，N 为本轮新编号。可以在材料保留期间用 `choose` 延迟加载浏览器脚本，检查两个盘的同名目录。使用门户提供的[下载文件](../../web/lab-portal/src/examples/train_fsdp.py)，临时上限为 2 核、8 GiB，输入为独立的 `corpus.txt`。检查每个进程的参数份额、训练误差、模型和优化器恢复、ZIP 内四个分片及元数据。只检查压缩包结构与校验值，不在控制机加载模型。
- 验证原生续训时，先对 `--fsdp --attempt N` 做完 `prepare`、`start`、`verify`。保留验收项目，追加 `--continuation`，顺序执行 `prepare`、`start`、`verify`、`cleanup`、`removed`。核对第二份单次授权、原断点摘要、第 21 至 40 轮、两份 ZIP 和临时目录清退。断点缺失、主动取消后续跑和逐步数值对比见 [Qwen 验收](live_gpu/qwen/README.md#从门户历史任务续训)。
- 验证单侧故障时，在 `prepare`、`choose`、`start`、`verify`、`cleanup`、`removed` 各步都加 `--worker-exit --attempt N`。临时上限为 2 核、4 GiB。四个进程完成一次求和后，第二台上的一个进程主动退出。预期状态为 `failed`，必须命中脚本标记、两侧进程日志、首台运行确认、第二台退出时间及模拟账单。确认资源已回收，验证故障前写入的文件仍可下载，再清理专用目录。
- 中断时检查原回执和已提交任务。若临时提高的额度还在，使用对应程序的 `restore` 核对修改版本，等待资源清退并复原。原额度已恢复时用 `resume` 复用原申请，不要删回执重建。每次使用同一 `--attempt` 编号和相同选项。单机验收也支持 `--attempt`，仅在需要额外回归时使用新编号。

**跨盘训练与停机读数**。仅限授权的独立验收账号。使用 [project.py](live_gpu/project.py)，与示例共用互斥锁，保留单独的 `target/live-gpu/project.json` 回执。不要删除回执重做。下列动作分步执行，已验收的实例可用 `removed` 只读核对。

1. `manual` 可单独运行，只读核对手填路径、跨盘命令、单脚本和未授权公共库的提示。`prepare` 检查账号、原额度和停机状态，在“我的项目”和“我的实验文件”分别新建随机测试目录。浏览器选择嵌套脚本，手填参数，再选择独立样本。`choose` 可重查页面。
2. `measure` 在启动任务前可选。仅扩写已核验的测试配置文件并创建一次性实验盘文件，比对两个盘的已用和可用字节。通过版本条件恢复原内容、清理实验盘，再等待负向变化。期间不启动工作区。
3. `start` 申请并批准一次 5 分钟单卡训练，核对实际显卡、只读输入、模型参数和资源释放。中断后 `resume` 复用原申请，`verify` 只检查已有结果。失败时不要额外申请或扩权。
4. `cleanup` 创建临时 CPU 工作区，通过本人权限检查文件树和内容摘要，仅移除本次测试文件和结果副本，最后回收临时工作区。保留原工作区和审计记录。`removed` 先刷新网盘父目录，再核对各路径消失。

**实机只读公共库**。从 01 运行[输入目录验收](live_gpu/nas_input.py)。以下两种方式都使用临时隔离命名空间和两台计算节点的缓存训练镜像，不占显卡。结束后确认临时资源已移除。不要借用学生的挂载。

- `python3 -IBu scripts/review/live_gpu/nas_input.py --sample` 只挂载临时内存盘。用带空格的中文子目录和嵌套脚本测试 `--data /input --epochs 20`。检查程序拒绝缺失目录，并且能区分所选目录、上层目录和项目里的同名样本。此项不连接 NAS。
- `python3 -IBu scripts/review/live_gpu/nas_input.py --verify` 预绑定两个只读静态卷，使用单文件样例。核对 `/input` 和对应公共库为同一个 NFS 挂载，只访问挂载元数据。退出后先清理命名空间，再清理无动态供应的临时卷对象。

以下是独立的历史硬件和环境验收，可能在正式集群消耗资源。核对版本与试点授权后再使用。

- [实机双卡测试](r72/ddp_probe.py)读取已提交的学生示例和运行器，依次在两台节点创建与外部隔离的临时 Pod，从项目副本创建和校验开始，核对实际显卡、Python 单次启动、双卡分批计算和合并梯度，再检查 DDP 两个进程、日志末行、梯度同步、CPU 加载和退出释放。
- [单账号试点](r68/accept.py)使用指定的 QA 账号、已开通的交换目录和活动 CPU 模板。`--exchange` 测单卡，`--ddp` 测双卡。依次执行 `prepare` 和 `run`，两次使用同一选项。该流程会创建临时网盘项目、申请并审批短期额度、实际提交训练、撤销授权，用临时 CPU 工作区读回结果并清理。
- 如果中断，用同一选项运行 `status` 核对当前状态。已提交任务时用 `finish` 接续观察和回收。保留原试点回执，不要重建同名项目或重复审批。只在上一次全部清理后开始下一次。
- [正式页面检查](r72/portal.cjs)中的 `ddpform` 和 `ddpresult` 只读。前者检查选卡和下载，后者从已结束的试点回执中定位本人的任务，再核对实际运行信息、重跑参数和粘贴命令。后者要求控制机上保留完整回执。

## 个人盘与网盘实机验收

使用控制机上的专用验收账号。以下步骤会写入随机命名的测试项目，临时申请一张空闲 T4，并启动短时 CPU 工作区。先核对[运行版本和挂载](../operations/r76/README.md)、终端中的当前集群以及验收账号是否空闲。每步通过后再执行下一条。

```bash
python3 -IBu scripts/review/r76/roundtrip.py upload
python3 -IBu scripts/review/r76/training.py
python3 -IBu scripts/review/r76/roundtrip.py results
python3 -IBu scripts/review/r76/workspace_files.py setup
python3 -IBu scripts/review/r76/workspace_files.py chunks
python3 -IBu scripts/review/r76/browser.py
python3 -IBu scripts/review/r76/browser.py --mobile
python3 -IBu scripts/review/r76/workspace_files.py cleanup
```

- [上传和下载](r76/roundtrip.py)先验证同名冲突与显式更新，再用真实文件页上传正式示例。[训练](r76/training.py)提交 `projects/` 下的目录，等待权重写完并回收授权。`results` 仅检查这次任务的下载和只读权限。
- [个人盘比对](r76/workspace_files.py)用工作区核验代码和模型摘要，创建应当隐藏的环境、缓存和链接。工作区关闭后可用 `verify` 重新检查列表、下载和 ZIP。`chunks` 另测分块上传 Notebook。[浏览器检查](r76/browser.py)覆盖两种宽度的个人磁盘、选项目、项目内输入、打开结果和下载权重，不再次提交任务。
- `cleanup` 在临时工作区逐个校验本轮目录和原始内容，再移除样本。它还会验证网盘的两个测试路径均已消失。可用 `removed` 复查。训练任务的正常历史记录保留。
- 中断时保留 `target/r76/personal-test.json`、同目录训练回执及原始示例。先核对已有任务、额度和工作区，不要另开一轮。上一次完整清理后，首次上传命令加 `--new` 才会保留旧回执并启用新随机目录。

[早期验收说明](README-R2-R8.md)仅供追溯。`r71/student_home.py --trial`、`r68/accept.py` 和真实站点浏览器脚本会接触集群或验收账号，均不属于 `check.py` 的本地流程。
