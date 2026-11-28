# R26：两计算节点镜像确认，新模板已启用

2026-11-28，新加坡时间。收到用户“我导入了”后实际查询节点镜像清单：
lab-t4-01及lab-t4-02均含固定引用9dac2333…，两节点Ready且可调度。
第一次第二台尚未上报，随后已出现，不误判为导入失败，也未要求重复操作。
没有通过root Pod/远程sudo绕过终端；普通SSH读marker被拒后，改以Kubernetes节点库存确认。

## 模板变更与验证

- 模板ID保持68050cc3…；新活动版本 **793165ff-3608-4b4d-84b0-d56644bdb93b**。
- 追加环境 **cpu-dev-diagnostics-r26** 并设为新建默认，固定9dac镜像；旧环境
  cpu-vscode-web-v4-145-2与原8b4e镜像映射保持。
- worker初步建议ID含`2026.11`的点，违反现有DNS-label校验。它尚未发布，统筹在发布配置中
  使用合法的新ID，不重指任何已发布ID；初步profile/catalog示例不作为实际发布输入。
- 使用已验中央模板tar，正常官方API上传/建立inactive版本，实际provisioner import succeeded，
  再核验五个参数、两个环境选项和新默认后激活。所有其余现网变量逐字保持，仅catalog/default
  两项变化，不用关闭应用的worker诊断profile覆盖配置。
- 原生rootless缓存镜像只读检查确认`/usr/bin/flock`、`/opt/code-server/bin/code-server`、
  `/opt/jupyterlab/bin/python`均为可执行路径。自有临时Buildah容器已删除，没有下载或真实节点执行。
- 普通r22a通过正常HTTPS OIDC实际读到新活动版本和两个环境选项；Scratch不再出现。

新镜像含Python/venv、Git、code-server、Jupyter、Node、Codex/Claude/dsh及ip/ping/DNS工具。
VSCode网页入口仍开启；**Jupyter网页入口仍关闭**，保持原现网全模板开关，不能仅因安装了
Jupyter就冒充入口已就绪。后续若开启，需按环境能力处理旧VSCode镜像没有Jupyter的问题。

## 保持与待验

20份PVC UID/spec和两运行工作区Pod UID/Running保持，A magenta-thrush-80仍connected；
B ivory-minnow-13的Pod原样。未启动新试验工作区、未重启或升级已有工作区，也未写用户文件。
现有工作区仍旧模板/旧镜像，因此不会自动获得新工具；新建可选择新默认环境。
旧a2不因模板发布而启动，旧e283版本保留。

新镜像的真实集群Pod/终端/应用启动还需新工作区验证；本轮没有把缓存命中或模板import
当作实际运行验证。跨Pod/PC/外网、受控网络policy、VPN和NAS镜像仓库均未在本轮接入。
Portal/Runtime已为R26，Policy仍R25；候选TLS、网关、预算、旧路由和用户数据不变。

证据：本包`evidence/{compute-cache,template-live}.json`、`template/{created,prepared,parameters,activated}.json`、
`checks/image-paths.json`。正常维护会话已退出、专用Coder进程已terminate/wait回收。
所有worker暂无新任务，不重跑旧矩阵或SHA审计，保.kube与未跟踪W5报告。
