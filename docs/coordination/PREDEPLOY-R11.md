# 隔离候选部署准备与第一阶段范围

状态：2026-11-17（新加坡），**身份优化镜像已独立验收通过，首次集群窗口尚未执行**。
见[R11F报告](../reports/COORDINATOR-R11F.md)。四镜像R10保持；身份部署新增修订5a3920c。
完整A0包现位于 `/home/jay1an/coder/target-r11/foundation-a0-v2`，含11对象及私有初始化输入，
按[首次基础窗口](JOINT-A0-R11F.md)等待用户确认。全部worker暂停，不再派旧修复。
下文最初10对象/未齐输入是前次预案，新的A0包与R11F结论优先。

## 已准备的实际文件

中央 `/home/jay1an/coder/development/target/review-round11-7f967bb8/prepared/`：

| 文件 | 内容/状态 |
| --- | --- |
| `a0-namespaces.yaml` | 仅 `lab-candidate-r8`、`lab-coder-official` 两个候选 Namespace |
| `a0-storage.yaml` | 三个新 Retain PV 与三个 PVC；均与9个旧PV无名称冲突 |
| `a0-postgres.yaml` | 固定已缓存 PG18.6 摘要的 StatefulSet/ClusterIP Service |
| `image-provenance.json` | 四个真实镜像来源；尚未导入集群，不能假定 digest 别名可用 |
| `candidate-https.csr` | 三个候选 DNS SAN 的新证书请求，签名请求自身验证通过，尚未签发 |
| `certificate-request.json` | CSR摘要与候选主机名；私钥仅在本目录 private/，不进Git |
| `PLAN.json` | 明确 prepared/not-authorized/not-applied，列出缺少的输入和旧卷保护 |

上述 **10 个非 Secret 对象**尚需候选 `postgres-auth` Secret 才能完整启动；未生成虚假
Secret或既有对象证据，不输出一个假绿色的全平台 stage-A.yaml。

## 第一现场窗口拟执行什么

完成身份镜像修订与私有输入审阅后，再确认现场窗口；此前“确认”仅批准R10构建，
“下一步”本轮按部署准备推进，不自动扩展成集群写权限。

先做独立数据库/运行包基础，正式入口与两用户工作区随后分阶段：

1. 只读管理员预检：核对 `/data` 的设备/UUID、候选目录不存在、候选PV/PVC/NS无冲突；
   在实际节点核对缓存中的manifest/config/架构和精确alias；查看网关证书路径元数据，
   不读取或输出私钥/账号密码。
2. 独立候选目录 `/data/lab-candidate-r8/{postgres,postgres-backups,runtime-pack}`。
   数据与备份子目录按新PG容器 UID/GID999设置；运行包复制自已验收R9E包并校验，
   保留 Terraform/helper/provider 可执行位，只读使用。不碰既有目录与卷。
3. 仅创建上表两个Namespace、3PV/3PVC、候选DB Secret、PG Service/StatefulSet。
   PG服务不发布NodePort。验证PVC Bound、真实PG就绪与候选三库/分角色初始化，再保留
   新库初始化备份。三库名仍为 `coder_candidate_r8` / `policy_candidate_r8` /
   `keycloak_candidate_r8`，不恢复旧库覆盖它们。
4. 后续才接身份/基础服务、候选域名证书和同源路由；先取得真实RO token和两位Coder
   UUID，再启用精确两用户准入/初始零额度/Home，之后CPU与单T4。正式序列沿用
   `deploy/coder-candidate/JOINT-OPS-R8.md`，不得提前发布可启动工作区模板。

运行包 **PVC 名保留** `lab-coder-official/lab-platform-runtime`；本轮预案将集群级 PV 名
设为 `lab-candidate-r8-runtime`，host目录用新候选根下的runtime-pack。不会复用模板中
`/data/lab-platform/...` 的旧根，不修改旧卷绑定。

## 镜像导入的准确引用

四个业务镜像未来须在其可调度节点分别导入；当前只在本机构建存储，不在集群。
R10归档内名称为 `localhost/<service>:r10-v1`，部署引用为实际 manifest digest：

```sh
# 留给已确认的管理员窗口；此处没有执行。
sudo ctr --namespace k8s.io images import --platform linux/amd64 <本轮对应OCI归档>
sudo ctr --namespace k8s.io images tag \
  localhost/<service>:r10-v1 localhost/<service>@sha256:<实际manifest摘要>
```

导入后要读回目标manifest/config及CRI是否能解析该digest名称，不以tag存在代替证明。
不执行 `--force` 覆盖别人的引用，不运行共享镜像prune。以上命令参数已用本机
containerd v2.3.6 `ctr ... --help`核对，只读help不访问管理socket。

## 当前尚需收口的输入

- **已关闭：Keycloak优化镜像。** 原W2已补齐，统筹独立8/8通过，不再执行旧提示词。
- **私有输入：** 新库/IdP bootstrap/CSRF/内部角色凭据；Coder RO token在私有bootstrap
  后签发，不用占位token或ALL token冒充。尚未对真实库/Secret写入。
- **正式入口：** 当前公开证书只含旧 `coder.lab.internal` 及旧app域，不含候选SAN。
  新CSR已准备，须后续使用实验室信任链签发，并将公共CA按实际容器信任配置接入；
  原网关配置需管理员只读核验后再生成追加配置，不直接覆盖。
- **DNS与连通：** 两候选域在服务器上未解析；NodePort30080–30083未占用。不能用
  HTTP回环或跳过TLS校验替代正式浏览器验证；CNI/NAT后的实际来源和issuer HTTPS仍待现场。

## 保数据回滚与验收门槛

基础窗口失败即停止推进。冻结本次新创建者，保留新PG目录/库、备份、全部新旧PV/PVC、
Namespace和运行包；不删除旧数据，不重启旧平台。后续若已有运行工作区，按联合手册先
冻结创建者，保持Policy/Runtime观察至真实释放，再停观察者，不能倒置顺序。

正式操作前还须把私有Secret、最终manifest、对象白名单、路径和文件SHA固定到新的执行
清单中供用户确认。目前这份预案与CSR可审阅，但没有宣称全平台已可上线。
