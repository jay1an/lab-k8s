# R11 部署前准备：门户启动通过，身份镜像需要定点修订

日期：2026-11-17（新加坡）。产品仍为61ebbe4；本轮没有修改Go/React/身份业务或准入规则。
协调定位 `coordination-round11-predeploy-review-v1`。R10四镜像与helper验收继续有效。

## 已完成的部署前工作

- 只读集群刷新：3节点Ready，两计算节点各2张GPU allocatable；候选7个Namespace尚未
  创建；NodePort30080–30083无冲突；旧平台11控制器仍为0，9PV+9PVC继续Bound。
- 现场存在旧的 `coder-workspace-persistent-home` VAP/Binding，共2个对象；新Runtime
  准入尚未部署。不能把“没有新webhook”误写成“集群完全没有准入”。
- `/data` 为 `/dev/sda1` ext4，UUID `885c6f80-ad07-4926-a066-46a997e380d8`，挂载参数有
  prjquota；这只是只读信息，不证明新Home的硬限额已设置或EDQUOT已验收。
- R10封存包SHA校验exit0。未修改原包或重新构建四个已通过镜像。
- 生成了基础阶段10个非Secret对象清单、新候选目录/卷计划、实际镜像来源和CSR。
  所有文件只写本机新私有target，没有apply。详情见[第一阶段预案](../coordination/PREDEPLOY-R11.md)。

中央证据根：`/home/jay1an/coder/development/target/review-round11-7f967bb8/`，0700。
inventory含只读查询，prepared含预案，smoke含实际启动配置/日志/结果；私钥不进Git。
本轮实际运行的QA已按字节固化为 `scripts/review/r11-readonly-image.py`，源SHA
`83572dafc3d0c87e637920becd2b1f185b2648c6ab97b63cad8679753cf96bf6`。它只在已建立的
普通用户namespace/独立network namespace内执行，输入为私有spec，不是部署入口。

## 最终Portal镜像在只读根下实际运行通过

不是旧用户态Nginx替代：本轮直接加载R10的实际Portal OCI，保留镜像入口和启动命令，
用rootless user namespace与独立network namespace运行，UID/GID101、drop全部cap、
noNewPrivileges，runc的root.readonly=true。可写路径仅tmp/cache/run。

`/healthz` 返回200且精确body=ok；`/lab/` 返回200。进程正常停止exit0，wait回收且删除
本次构建容器。证据 `smoke/r11-portal-readonly.result.json`，根只读配置见对应bundle。
因此关闭“实际Portal镜像未启动”的该项，不重做已通过的HTML来源和完整浏览器身份实验。
本轮没有测试新的公网TLS或集群中的Portal。

## 新发现的Keycloak生产启动阻塞

下载官方26.8.2固定amd64镜像：
`quay.io/keycloak/keycloak@sha256:4da21f9a53bcbac1026a0d654b740a81e98e5de4c45457076acc74b4d94b1551`。
没有用节点缓存里另一个旧Keycloak版本替代。

按生产YAML的 `start` / PostgreSQL / health enabled / metrics disabled 参数，在
UID1000/GID0、只读根、data/tmp可写条件下真正执行，**exit1**。错误发生在连接数据库前：

```text
Changes detected in configuration. Updating the server image.
java.nio.file.FileSystemException:
/opt/keycloak/lib/quarkus/transformed-bytecode.jar: Read-only file system
```

同版本、同参数的可写根对照先完成 `Server configuration updated and persisted`，
随后才因本次刻意使用的合成DB `127.0.0.1:1` 而connection refused。此对照不是健康正例，
也不用于建议放开生产只读限制，只定位自动augmentation的写入需求。

两次都只运行本机私人user/network namespace；没有宿主监听、真实账号/库、管理socket
或集群写，两个进程均已退出并wait回收，测试容器删除。只读结果见
`smoke/r11-keycloak-readonly.result.json`，对照见 `r11-keycloak-writable-control.result.json`。

修复方向是构建期提前配置、使用优化启动。与[Keycloak官方容器文档](https://www.keycloak.org/server/containers)
及[构建期/运行期配置说明](https://www.keycloak.org/server/configuration)一致；本轮实测针对
上述固定26.8.2，不照抄文档latest。实现交[原W2提示词](../coordination/workers/R11-W2-keycloak-readonly.md)，
需要真实合成PG与健康200正例后才能关闭。统筹没有代修身份产品。

## 入口与持久化准备

- `lab-portal-gateway.service`仍active；普通用户不能读`/etc/lab-portal/caddy.json`。
  没有为此提权或覆盖现有配置。
- 仅提取现有443公开证书作元数据检查，未发送应用请求，未据此宣称TLS信任通过。
  SAN含旧coder域/旧app域/IP，**不含候选主机名**，不能复用它充当候选证书。
- 三个候选DNS SAN的新CSR已生成，自身验证通过：coder-candidate、其app wildcard、
  idp-candidate。私钥仅放新私有prepared/private目录，未签发、安装或读取既有CA私钥。
- 服务器上两候选主机名尚未解析；正式CA签发/容器信任/DNS/Caddy/NAT连通仍待联合窗口。
- 新运行包PV预案为 `lab-candidate-r8-runtime`，PVC仍为
  `lab-coder-official/lab-platform-runtime`，host根改用 `/data/lab-candidate-r8/runtime-pack`；
  与现存PV无冲突，不复用旧路径。候选PG的data/backups为同候选根下独立目录，均Retain。

## 当前派工与权限

只沿用原W2补一个生产镜像启动问题。其分支`worker/w2-round6-auth-evidence`目前干净，
起点`1aeb605`，任务相关身份目录与中央一致；无需整体合并旧worker分支。
W1/W3/W4继续暂停，不新worker，不重做R6/R7/R8已过矩阵。

本轮没有sudo、集群写（含server dry-run）、真实库/账号/Secret、NFS/chown/配额、
containerd导入、DNS/TLS/Caddy写；没有自动恢复旧平台或过期演示。私有bootstrap输入与
正式入口资料未齐，不给出假绿色可执行全平台stage-A。W2完成后统筹先独立验收，再与
用户确认具体现场对象/路径/镜像和保数据回滚，随后进入真实部署。
