# R9 统筹验收：程序制品通过，部署封装还需补齐

日期：2026-11-16（新加坡）。已合并 W1 报告 `3e10e86` → 中央 `1fa8d96`。
代码冻结仍为 `coordination-round8-code-accepted-v1`（`61ebbe4`），**没有重新打开已通过的
R8功能/鉴权修复**。本轮协调定位 `coordination-round9-pack-review-v1`。

实际发布目录（已确认0700）：
`/home/jay1an/coder/target-r9/release-4bc09d3-20261116T130510`。
W1报告只给了通配路径，统筹已定位以上实际目录；未修改该目录。

## 独立验证通过的部分

新增本机验收程序 `scripts/review/r9-release-probes.py`，执行结果 **8通过/4失败**，完整
证据 `target/review-round9/release-10d5f1e8/review.json`，无集群/daemon访问。

- sourceRef `4bc09d3442b6d44f006142c0e18d56df3d5f8f98` 与冻结ref的真实Git树都为
  `0887cc909310bce34deb9c659f063e483815341b`，manifest记录属实。
- **90个SHA256全部匹配、payload覆盖完整**。两个SHA256SUMS自身不列入相互校验；没有
  将新增/未登记payload忽略。四个Go服务/助手均为可执行linux/amd64，hash与组件manifest相符，
  Go build info为1.26.10、CGO_ENABLED=0、linux/amd64。
- candidate runtime-pack 的既有真实校验器 exit0/ok=true；官方Coder hash、terraform/
  helper与三provider文件均通过包校验。
- 在统筹本次临时目录用**实际发布镜像源**离线安装coder2.20.0、kubernetes2.38.0、
  external2.3.4，terraform init exit0。进程专属配置排除registry下载回退，未改包/全局缓存。
- Portal为正式production、fixture=false、source_verified=true、dirty=false；逐文件hash和
  sourceRef匹配。公开退出JSON与W2 export完全相同，不含密码/token字段。
- imageDigest均如实null，未用binary SHA伪装镜像摘要。缺OCI builder本身不作为本轮失败。

## 四个未通过项（均是R9已要求的封装内容）

1. **存储工具离开源码树不能启动。** 从包外临时目录、移除LAB_STORAGE_REPO继承值，运行
   发布包内lab-storagectl --help即exit1：`storage contract not found`。compat.py仍需
   scripts/storage/storage.py等共享实现，而包里只有lab-storage/，没带共享目录/自包含入口。
   不应通过指回开发工作树来掩盖缺依赖；需把审核过的共享源码和包内相对定位一起交付。
2. **四服务的完整镜像上下文缺失。** Policy/Runtime/Resources/Portal没有各自可用Dockerfile、
   context目录和实际build命令，manifest也没给出处。runtime-pack自己的Dockerfile存在并
   不能替代其它服务。没有构建工具可以保持镜像未构建，但创建这些封装文件不需要root。
3. **公开退出配置尚未接入部署。** portal-identity-config.json只是单独文件；没有公开
   ConfigMap和Portal只读挂载覆盖。仅复制portal-html不会让/lab/identity-config.json可读，
   所以不能把生成了JSON等同正式退出交接完成。需交实际ConfigMap/Deployment补丁，不能
   改dist后仍沿用旧hash，也不能遮住整个html目录。
4. **缺可重建入口与实际操作步骤。** 发布目录顶层没有README、打包脚本或部署目录，
   manifest却写“exact build/import steps in README”。唯一代码提交仅报告36行，没有
   交付这套包的可重建程序。需要真实脚本/文件/精确命令和输入来源，不能让联合窗口再补实现。

这是部署封装未完成，不是已过的服务/前端业务代码又失败。只给原W1补包，W2/W3/W4
暂不派工，源码冻结不变，不新增worker。提示词见
[R9F发布封装修订](../coordination/workers/R9F-W1-complete-package.md)。

## 下一版验收约定

允许在deploy/platform/release/新增封装及文档，因此整个Git树可以因封装新增文件改变；
但服务、前端、契约、存储、已验收部署/模板等产品目录的Git tree必须与冻结ref相同。
验收程序实际比较这些目录，既不会让文档差异误伤，也不接受只改manifest自报来源。

包内manifest补齐buildContext/dockerfile/buildCommand、portal.identityDelivery、
operatorSteps/packager等字段；字段指向包内真实文件。仅填字段不能代替文件与行为验证。
换新不可覆盖目录重封装，不修补本次不可变包，已验证的binary/HTML/providers可按hash复用。

官方Keycloak镜像来源/摘要与C配额helper构建仍需具体材料。当前PATH确实未发现cc/gcc/
clang/zig；可复用可证实的旧helper，或交受控编译上下文/准确联合命令并保留blocked。
同样，真实镜像构建/导入、私有token/真实UUID/UID/CA/DNS等仍待联合，不能编造成功。

## 临时入口及数据状态

原cand-d0a92463f0已按预定TTL于 **2026-11-16 21:26:39 SGT** 自动结束。统筹确认handoff
已撤、4320/49529/38625/53541均不监听；这不是本轮手动停止。不要继续给用户旧4320登录链接，
也不要为了发布验收恢复4190/历史演示。后续入口由正式候选阶段给出。

本轮未root/sudo、未访问管理socket、未集群写/server-dry-run、未真实库/账号/NFS/配额/
镜像导入/DNS/网关变更；旧部署数据、卷、源码和备份保留。
