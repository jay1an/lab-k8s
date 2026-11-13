# Coder 集群看板

Cluster 是 Coder v2.38.7 登录后的英文页面，桌面导航和手机菜单都能打开。它请求同源的 `GET /api/v2/lab/cluster`，沿用 Coder 的身份中间件。CPU/RAM 实际用量来自 Metrics Server，调度预留量来自所有已绑定且未结束的 Pod 的有效 requests，按节点汇总。剩余量是 allocatable 减去该汇总，实际调度还受节点状态、亲和性、挂载条件和资源竞争影响。Kubernetes 临时存储的 requests 与节点文件系统已用空间分别展示。

逐卡利用率和显存来自节点上的 `nvidia-smi`，已分配状态来自 kubelet PodResources 的设备 ID。响应只发布节点内卡号、型号、占用状态、利用率及显存。系统盘和数据盘的容量及用量由文件系统统计提供。采样缺失或超过 90 秒时页面显示不可用。集群访问使用 Coder 服务进程的 ServiceAccount，读取节点、Metrics Server、Pod 列表及遥测 Namespace 的 ConfigMap。工作区 Pod 沿用原权限。页面和 API 仅提供聚合值与节点、卡、磁盘状态。

## 构建

使用 [固定的上游提交](https://github.com/coder/coder/commit/2a7bf826071c845d07079fad601c08a7b942efb0) 的 [源码归档](https://codeload.github.com/coder/coder/tar.gz/2a7bf826071c845d07079fad601c08a7b942efb0)，以及 Go 1.26.10、Node 24.14.0、pnpm 10.33.2、Python 3。环境中若需要代理，通过构建工具的标准代理配置提供。构建器校验归档，应用 Coder 接入和 Go 依赖锁，运行 Go 单测，输出嵌有网页资源的 Linux amd64 可执行文件。

```sh
sh deploy/coder-pilot/cluster-dashboard/build.sh "$CODER_SOURCE_ARCHIVE" "$NEW_BUILD_DIR"
```

## 现有试点发布与回滚

先保存当前 Deployment、原 Coder 二进制及其 SHA-256。复用原试点运行文件，仅从当前 Coder Pod 的 `/var/lib/coder` 打包 `pilot-bin/terraform`、`.terraformrc`、`provider-mirror` 和 `cache/coder/site/orig/bin`。校验归档和两个 Coder 可执行文件。先用独立 PostgreSQL、Restricted Namespace 和同样的只读权限验收新版本。

用 `prepare-rollout.py` 从当前 Deployment 生成正向与回滚 JSON Patch，传入新二进制 SHA-256、计算节点角色标签键和 GPU 型号标签键。应用 `rbac.yaml` 前做集群 dry-run，再 dry-run 正向补丁并对结果校验回滚补丁。部署后根据正向补丁里 Pod 模板的 `lab.example/coder-release` 标签找到新 Pod，解包运行文件至 `/var/lib/coder`，上传新二进制至 `/var/lib/coder/pilot-bin/coder`。校验 Pod 内二进制 SHA-256 并设置执行权限，最后创建 `pilot-bin/ready`，等滚动更新就绪。旧 Pod 会持续提供服务，直到新 Pod 就绪。

回滚时使用同一套 `rollback-patch.json` 恢复旧 Pod 模板。若旧 Pod 需要重建，使用相同归档及已校验的原 Coder 二进制，填充新建的旧版 Pod，再创建 `pilot-bin/ready`。回滚完成后移除本次增加的 ClusterRoleBinding 和 ClusterRole。保留 Coder PostgreSQL、工作区和个人卷。

当前试点继续使用缓存基础镜像及 `emptyDir` 中的版本化运行文件。若 Coder Pod 被重建，需要从版本包重新填充。持久发布仍需把这些文件打入可重建的镜像。

## 节点遥测

`collector/render.py` 接收经核对的节点、固定镜像、系统盘与数据盘介质，以及 Kubernetes API 的 Service 和端点地址。GPU 节点还需 NVIDIA runtime。采集器运行在独立的 `lab-coder-telemetry`，无 Linux capabilities，使用只读根文件系统，挂载 kubelet PodResources 目录及数据盘上的 `lost+found`。这些宿主目录读取限于平台采集器。每个采集器只可更新同名 ConfigMap，并且只能向 API 地址出站。

用 `build.sh` 生成 `node-telemetry`，记录 SHA-256。在导入新清单并核对 Pod 位置后，上传到各 Pod 的 `/runtime/collector.new`，校验 SHA-256，设为可执行，再原子重命名为 `/runtime/collector`。当前试点使用临时运行卷，采集 Pod 重建后需重新填充。回滚可删除此遥测 Namespace，旧 Coder 版本可使用原有 ClusterRole；工作区、用户数据和 PVC 独立。
