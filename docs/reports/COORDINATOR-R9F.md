# R9F 验收：基础12项通过，实际重建和网页封装未通过

日期：2026-11-16（新加坡）。W1提交 `8305248` 已合入中央 `a44736a`。
业务代码冻结仍为 `61ebbe4`；本轮没有修改已验收的Go/React/权限/存储规则。
协调定位 `coordination-round9-execution-review-v1`。

实际包：`/home/jay1an/coder/target-r9f/release-20261116T134342`，0700、旧包保留。

## 已经通过的部分

独立复跑 `r9-release-probes.py`：**12/12**，证据
`target/review-round9/release-c10326ba/review.json`。151个payload hash一致；产品tree、4个
amd64 binary、runtime-pack、三provider实际离线安装、正式Portal元数据、公开身份JSON、
存储包外--help、context文件存在、ConfigMap挂载结构和镜像null状态均通过。

本轮W1确实补齐了存储共享依赖、四个context与公开配置挂载文件；这些不重新派工。
缺builder/镜像未构建仍是如实的联合步骤，不把缺root本身判为本轮失败。

## 实际执行发现的三类封装错误

基础12项里的“打包器存在/上下文存在”不证明它们执行后可用。进一步运行真正的打包器与
发货Nginx配置，发现以下问题，仍属于原R9可重建/保留已审查配置的交付要求。

1. **打包器无法重建交付的包。** 使用包内 `tools/package-release.py`，干净W1源码工作树、
   同一冻结ref和实际artifact输入，程序exit0/ok=true，却将完整manifest替换成只有7个
   基础字段的小JSON，丢失components/runtimePack/portal/operatorSteps/packager/toolchain。
   从当前R9F成品再封一次也会丢，证据 `review-round9f/rebuild-5f28390b/review.json`。
   从原已验证R9输入生成R9F时还没有生成context、存储wrapper、公开挂载等新材料的代码。
   当前成品能过12项，脚本重建结果不能过相同检查，交付尚不可重建。
2. **README的校验命令不能解析。** Python heredoc有 `pathlib.Path(.)`、`base/SHA256SUMS`、
   `n.lstrip(* )` 等缺失引号；AST解析在第3行即SyntaxError。文档也未给出真正重建调用，
   并引用了包里不存在的相对脚本路径。需要可执行的校验/重建命令和准确的源码/包根路径，
   而不是仅有步骤标题或不能运行的示例。
3. **镜像context换掉了已过的Nginx配置，破坏/lab路由。** 当前context/nginx.conf的SHA为
   ebad94cf…，冻结配置和HTML构建元数据中的SHA为1201c23d…；它不是报告所说的已审查配置。
   新配置只有location /的通用首页回退，缺/lab前缀重写、静态文件404与独立healthz。
   用实际发货配置、实际HTML及模拟只读挂载的公开JSON运行用户态Nginx：

   | 请求 | 实际结果 |
   | --- | --- |
   | /lab/ | 200 首页（正对照） |
   | /lab/assets/实际脚本.js | 200 **首页HTML**，不是脚本 |
   | /lab/identity-config.json | 200 **首页HTML**，不是退出配置 |
   | /lab/assets/not-present.js | 200 首页，应404 |
   | /healthz | 200 首页，应独立ok |

   因此仅检查首页200会放过浏览器无法加载脚本、退出配置解析失败的问题。需恢复冻结的
   Nginx配置与相应启动prefix，保持只读根与USER101，不改已验证HTML或给旧metadata改hash。

## 复现与边界

新增 `scripts/review/r9f-execution-probes.py`，除完整重建外，检查README语法、context配置
与冻结Git/hash一致，再跑真正HTTP资源请求。最终执行证据
`target/review-round9f/execution-71b2fda4/review.json`（1个首页正例、8个失败判据）。
临时路由单独证据为 `review-round9f/portal-c0c087e0/review.json`。

Nginx验证用现有用户态1.24.0，替换仅限临时监听/路径/日志，原路由不变；不是运行最终1.27
容器，未宣称已验证其真实镜像/只读根全部行为。构建镜像的实际验收仍留后续联合窗口。

语法检查只解析README校验片段，没有执行README里的管理员步骤。所有重建输出都在统筹
新建的target目录，原R9/R9F包未改；未执行root/管理socket/集群写/真实库/NFS/导入/网关。

## 下一步

只由原W1修上述三类发布执行问题，见
[可执行发布封装提示词](../coordination/workers/R9E-W1-executable-release.md)。不新worker，
不重开R8，W2/W3/W4继续暂停。验收标准是**脚本新生成的包也通过12项、发货Nginx真实
返回正确资源、README命令可用**，不是只让一份手工成品通过文件存在检查。

保留真实imageDigest=null/未知私有输入blocked，不能因此编造摘要或READY；未知Keycloak
镜像/配额helper编译材料仍需列准确最后步骤。原4320已按TTL结束，不恢复旧演示。
