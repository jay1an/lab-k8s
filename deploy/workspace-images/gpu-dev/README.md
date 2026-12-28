# GPU 工作区镜像

先做[离线输入检查](../README.md#先检查构建位置)。在 01 用普通构建账号从仓库根目录运行，给本次构建选择一个未用过的标签。

```sh
image=lab.local/gpu-dev:local-01
sh deploy/workspace-images/gpu-dev/build.sh "$image"
sh deploy/workspace-images/gpu-dev/smoke-entrypoints.sh "$image"
```

本次在 01 重建时，即使基座已经在本地，生成镜像层和最后提交也会同时占用几十 GiB。01 的构建和补齐基座操作先检查数据盘，至少需要 76 GiB 可用空间（预留临时工作量 56 GiB、日常余量 20 GiB）。这项检查不调整工作区容量。已有镜像的启动检查不需要额外的 56 GiB。两个基座都缺失时，恢复的镜像还会留在本地，建议开始前至少留出 100 GiB。

## 输入和输出

[配方](Dockerfile)继承 `lab.local/cpu-dev:r15k` 中的编辑器、JupyterLab、Node 和命令行工具。从 `lab.local/cuda-dev:r15s` 引入 CUDA 12.8、Python、PyTorch、NCCL 和离线安装包。工作区监控命令取自 [workspace-observability-r31](../../workspace-observability-r31)。

构建前会比对[本地镜像配置 ID](../versions.json)和配方。配置 ID、镜像清单摘要和归档文件校验值分别对应不同对象，不能混用。不得用未验证的同名镜像顶替。调整基座需一起更新配方和清单，并重新验收。

脚本在本地 Buildah 库中保留新镜像，拒绝覆盖已有标签。构建期间不拉取远端镜像，临时目录只放配方、监控命令和构建工具的临时文件。不要把共享构建库当作可删除的临时目录。

## 本地基座缺失时

先检查 `build_history.py status` 和数据盘的剩余空间。只有提示基座缺失时才需要下面的命令。

```sh
sh deploy/workspace-images/gpu-dev/build.sh --restore-bases
```

命令只补缺少的基座，分开检查每个离线包的 SHA-256、文件层、平台和配置 ID。已存在且 ID 相同的标签会跳过，同名异物会停止。恢复期间使用与构建相同的锁，不会构建新版本，也不会联网。完成后再运行开头的构建和检查。

01 的 Buildah 直接读取缺少名称标签的 `oci-archive:` 时可能在 `/var/tmp` 额外展开一份。脚本在数据盘校验并展开为 `oci:` 目录，再按配置 ID 导入。不要在系统盘上手工展开 CUDA 包。

## 检查范围

`smoke-entrypoints.sh` 使用两个临时普通账号检查身份解析、主目录读写及 PyTorch 导入，在容器回环地址检查 JupyterLab 和 code-server。检查结束后删除本次临时容器和目录。

真实显卡检查需要计算节点上的独立验收任务。`gpu-smoke.py` 随验收材料提供，不装进镜像。只在 01 验证通过不能据此更新学生模板。
