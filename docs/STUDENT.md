# 第一次使用实验室算力

在实验室内网或已接入的 Tailscale 网络打开[门户](https://coder.lab.apple1ab.site/lab/)。门户、[Coder](https://coder.lab.apple1ab.site/) 和[网盘](https://cloud.lab.apple1ab.site/)共用实验室账号。

管理员会给你账号和初始密码。首次登录按提示换成自己的密码，无需邮箱。忘记密码时联系管理员，只需提供账号，不要发送旧密码。

## 写代码

1. 首次进入门户时，如果管理员已选开发档位，页面会自动显示准备进度。看到“等待管理员开通开发环境”时，复制页面上的账号发给管理员。只登录网盘不会开通计算盘。
2. 打开[新建工作区](https://coder.lab.apple1ab.site/lab/workspaces/new)，保留 CPU，按常用工具选 JupyterLab 或 VS Code。初次试用可选 1 核、2 GiB。
3. 从[我的工作区](https://coder.lab.apple1ab.site/lab/workspaces)进入终端或应用。代码放在个人盘 `~`，例如 `~/projects/demo`。

在工作区终端安装依赖，例如 `python -m pip install numpy`。同一工作区和基础环境下重启可继续使用。换镜像、换工作区或提交独立训练时，保留项目自己的 `requirements.txt` 方便重建依赖。

交互式 CPU 和 GPU 工作区可以通过 HTTP 和 HTTPS 访问公网。拉取代码时选仓库的 HTTPS 地址。独立 GPU 任务沿用原网络范围，离线训练需要的模型和数据请提前放进项目或只读数据目录。

要看这个工作区用了多少资源，在网页终端运行 `workspace-status`。画面每两秒刷新，按 `m` 看最占内存的进程，按 `c` 按 CPU 用量排序，按 `q` 退出。在 Notebook 单元格运行 `!workspace-status`，会显示一次用量，单元格随即结束。

这里的 CPU 和内存按当前工作区的额度计算，个人盘显示本人各工作区共用的空间。CPU 工作区显示“GPU 未分配”时，另行提交的训练仍可在 [GPU 任务](https://coder.lab.apple1ab.site/lab/training)里查看。

旧工作区遇到终端显示错误，可先用 `workspace-status --format text`，在 Notebook 里前面加 `!`。下次方便中断时，先保存代码、结束正在跑的程序，在[我的工作区](https://coder.lab.apple1ab.site/lab/workspaces)点“停止”，等状态变为已停止后选“更新并启动”。

不用工作区时点“停止”。关闭浏览器标签页仍可能占用资源。停机后文件保留，平台确认工作区已停止后会退回额度。

在[下载代码和模型](https://coder.lab.apple1ab.site/lab/guide?topic=download)粘贴公开项目主页，复制命令到工作区终端。GitHub 默认下载 ZIP，也可以选 Git 克隆。下载模型时，可以只取 `config.json` 先确认来源和目录。切换到另一个平台前，先核对同名模型的发布者和版本。

## 从电脑上传代码，取回训练结果

管理员开通目录后，先分别登录一次[门户](https://coder.lab.apple1ab.site/lab/)和[网盘](https://cloud.lab.apple1ab.site/)。等个人盘就绪，在[个人磁盘](https://coder.lab.apple1ab.site/lab/storage)点“我的项目”，新建 `demo` 文件夹，上传 `train.py`。工作区里打开 `~/projects/demo/train.py` 就是这个文件。已有项目放在 `~/projects` 下面也能看到。工作区可以保持关机。

| 放到哪里 | 怎么用 |
| --- | --- |
| 网盘的“我的项目” | 本人的 `~/projects`。可浏览、下载、新建文件夹、上传和更新代码。改名、移动或删除请在工作区操作 |
| 网盘的“训练结果” | 每个任务一个文件夹，只读。可下载单个文件或整个目录 |
| 网盘的 Documents | 个人文档，默认仅本人可见。工作区看不到这里的文件 |
| 网盘的“我的实验文件” | 开通后与工作区 `/exchange` 共用同一份内容。两边改动和删除都同步。CPU 停机后网盘仍可访问 |
| 网盘的 datasets、models | 适合共享给实验室的资料。上传完成后自动发布，同名拒绝覆盖。获授权的工作区从 `/datasets`、`/models` 只读访问 |
| 工作区个人盘 `~` | 本人的多个工作区共用。项目、运行环境和结果占同一块盘的空间，用量和备份见[个人磁盘](https://coder.lab.apple1ab.site/lab/storage) |

网盘只显示已开通的目录。`.git`、`.venv`、Python 环境、常见缓存和链接会被过滤。下载整个项目时也会跳过这些内容。普通文件里的文字会原样保留，密钥请放在项目之外。

## 跑一次 GPU 训练

交互调试需要持续操作 GPU 时，可选 T4 工作区。脚本能独立运行时，用[GPU 任务](https://coder.lab.apple1ab.site/lab/training)更省卡。账号需已开通任务功能并有可用额度。批准临时额度后仍由你决定何时提交。

在[GPU 工作区](https://coder.lab.apple1ab.site/lab/workspaces/new?pool=gpu-standard)里点“申请”或“重新申请”，填写用途和时长。点“返回创建工作区”可继续填写，等待审批时点“查看申请”跟进。原参数只在当前标签页暂存，重载网页或切换账号会清空。

开双卡工作区时，两张卡要在同一台机器上。账号额度足够但“本次可选 GPU”只有一张时，可以改选单卡，或稍后点“刷新余量”。这个按钮会保留已填参数。

第一次可以用[门户里的训练示例](https://coder.lab.apple1ab.site/lab/guide?topic=training)。下载或复制 [train.py](../web/lab-portal/src/examples/train.py)，单独放进一个新文件夹。使用默认命令 `python train.py` 即可，数据目录留空，无需安装额外依赖。打开“运行日志”可以看到 20 轮训练的误差变化。输出目录下的 `outputs/` 里会多一份模型权重。下载脚本不会提交任务。

### 用两张卡训练

在[新建 GPU 任务](https://coder.lab.apple1ab.site/lab/training/new)选“2 张”，可以直接从网盘提交。额度不足时，点表单下方的申请按钮。有一张基础额度就只需再申请一张。审批通过后回到原表单提交。

| 你的脚本 | 选哪种启动方式 |
| --- | --- |
| 已经支持 PyTorch DDP | 选“torchrun · 单机 DDP”。每张卡启动一个进程。脚本按 `LOCAL_RANK` 选择设备，只有主进程写共享的权重文件 |
| 脚本自己分配多张卡或自行启动多个进程 | 选“Python · 自行管理多卡”。系统只启动脚本一次 |
| 还在用普通单卡脚本 | 先用 1 张。仅增加张数不会自动让代码并行，两个进程也可能重复训练 |

第一次试双卡时，把 [train_ddp.py](../web/lab-portal/src/examples/train_ddp.py) 放进一个空文件夹。选择该文件夹，命令填 `train_ddp.py`，选 2 张和 torchrun。数据目录留空，无需安装依赖。日志里应能看到两个进程的设备编号和逐步下降的误差，`outputs/` 里只产生一份权重。

系统自动寻找同一台机器上的两张同型号卡。两台机器各空一张时会排队。当前每张 T4 可见 15 GiB 显存，DDP 会在每张卡放一份模型。可按单卡最低显存筛选，也可直接选型号。暂不支持跨机器训练。

### 查训练环境

提交页显示训练镜像里的 Python、PyTorch、CUDA 和 cuDNN 版本。[集群资源](https://coder.lab.apple1ab.site/lab/resources)显示各节点驱动支持的 CUDA 版本。任务详情保留本次选择的环境、实际运行节点和镜像摘要。用“再次运行”可以带回参数，重新调度的节点可能变化。

### 换成自己的项目

假设目录中有 `train.py` 和 `data/train`。两种提交方式任选一种。

- **在网盘选**。打开[新建 GPU 任务](https://coder.lab.apple1ab.site/lab/training/new)，点“从网盘选”，在“我的项目”里选 `demo`，运行命令填 `python train.py`。只读数据目录选“项目内”，填 `data/train`。已经放在“我的实验文件”的项目也可以直接选。无需启动 CPU 工作区。
- **从工作区发起**。新版工作区在项目目录里执行下面的命令，再打开输出的链接确认。旧版工作区没有 `lab` 命令时，可直接在门户填写。

```bash
cd ~/projects/demo
lab train --minutes 30 --input "$PWD/data/train" python train.py
```

`--minutes` 和 `--input` 放在 `python` 前面，脚本参数放在文件名后面。链接包含填写的参数，请勿加入密码或密钥。在同一个门户标签页内查看额度后，可点“继续填写”。刷新、关闭或退出后未提交的草稿会清空。

### 训练时文件在哪里

- 任务使用提交时选择的 PyTorch 环境。依赖在运行前按项目清单安装，训练过程中无法访问外网。
- 选择的数据目录会只读挂载到 `/input`。项目内的数据还能通过原相对路径读取。训练过程中请保持源数据不变。
- 其余项目文件会复制到个人盘，代码副本最多 512 MiB、5 万项。把大文件放在选中的数据目录内。脚本用 `./outputs` 这类相对路径写结果。
- 成功提交后可停 CPU 工作区。任务结束会释放计算资源。每人同时最多有一项排队或运行的任务。
- 在[GPU 任务](https://coder.lab.apple1ab.site/lab/training)中打开已完成的任务，点“在网盘查看结果”。如果脚本写入 `./outputs`，打开 `outputs` 就能下载。文件也在工作区的 `~/LabRuns/<任务编号>/project/`。运行日志可在门户查看，完整日志在 `~/LabRuns/<任务编号>/console.log`。

## 论文送审

1. 在[网盘的论文归档](https://cloud.lab.apple1ab.site/apps/lab_papers/)新建论文，选导师，保存草稿。准备投稿的论文也可以建档。未显示导师时请管理员核对绑定。
2. 选“论文材料”“原始数据”或“实验代码”等类别。可拖入整个文件夹，也可从网盘选取文件。新建目录后，下一次上传直接放进去。放错位置可点“移动或重命名”，无需重新上传。
3. 上传完成后核对材料和缺项说明，点“提交审核”。导师作出决定前，可点“撤回并编辑”。收到退回意见后，补充材料再送审。
4. 审核通过后材料锁定，系统按归档年份自动入库。收到存档回执，页面才显示“已归档”。后续补充请点“创建新版本”，原版保留。

遇到问题时，提供操作时间、页面、工作区名称或任务编号，以及页面给出的请求编号。不要转发登录链接、令牌或完整训练命令。
