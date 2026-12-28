# 工作区基础镜像

在 01 以普通构建账号操作。重建只影响本地，学生正在使用的版本由[工作区模板](../workspace-templates/README.md)中的摘要决定。新版本先做离线验证，设备与真实训练另行验收。

## 先检查构建位置

```sh
python3 -IB scripts/operations/build_history.py status
python3 -IB deploy/workspace-images/verify.py
```

第一条检查 01 的独立数据盘、旧路径和账号后台程序。第二条检查配方和工具版本。01 上的临时文件和默认输出放在 `/data/lab-assets/offline-builds/generated`。数据盘未挂载或空间不足时，先按[值班手册](../../docs/operations/RUNBOOK.md#01-构建与恢复)恢复。

## 生成 CPU 镜像包

```sh
sh deploy/workspace-images/cpu-dev/build.sh
```

- 使用本地 VS Code、JupyterLab 两个 OCI 包、Node 24 和已下载的命令行工具。可用 `VSCODE_OCI`、`JUPYTER_OCI` 指定离线包。
- `cpu-dev/offline/agents` 没有随仓库分发。在整个目录缺失时，脚本从[已登记的 CPU 归档](versions.json)只取对应文件层，校验摘要，在临时目录里恢复。已有目录不完整时会停止，保留现场文件。
- 完成后记录输出中的 `image_id`、`oci_archive` 和 `oci_sha256`。可用 `IMAGE_TAG` 指定包中名称，用 `IMAGE_ARCHIVE` 指定数据盘上的新文件。脚本拒绝覆盖原文件，退出时清理独立构建库。共享的 `lab.local/cpu-dev:r15k` 保持原样。
- `cpu-dev/smoke.sh` 是镜像内部的普通账号检查，不能在宿主机运行。

## 生成 GPU 镜像

按 [GPU 构建说明](gpu-dev/README.md)在共享构建库中使用新标签。CPU 重建产生的包不会自动替换 GPU 的基座。

个人镜像的[接收](personal-ingest/README.md)和[运行](personal-runtime/README.md)是单独的入口。学生上传文件不能当作这里的可信构建输入。
