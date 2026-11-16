# 原 W1：仅修重建脚本、Nginx封装与README实际执行

沿用 `/home/jay1an/coder/worktrees/w1-platform-storage`、原分支，不新worker/分支。
中央review定位 `coordination-round9-execution-review-v1`；产品冻结仍61ebbe4。
先读 `/home/jay1an/coder/development/docs/reports/COORDINATOR-R9F.md`。
你上次的包12项已真实通过；存储依赖、binary/HTML/provider与公开ConfigMap结构不返工。
本轮只改deploy/platform/release/的封装/文档生成及报告，不能改Go/React/权限/冻结配置。

实际输入路径：

- 已验证R9基础制品 `/home/jay1an/coder/target-r9/release-4bc09d3-20261116T130510`
- 当前R9F手工成品 `/home/jay1an/coder/target-r9f/release-20261116T134342`
- 两包都保留不改，在新的0700目录重新交付。

必须关闭三件事：

1. **让脚本真正重建完整包。** 现在复制后写7字段manifest，丢components/runtimePack/
   portal/operatorSteps/packager/toolchain；程序exit0并不能证明成功。以R9已验证binary/
   HTML/runtime等为输入，把存储共享依赖/wrapper、四服务context/Dockerfile、公开CM/
   挂载patch、README生成与完整manifest交接逻辑纳入程序，不只手改一份成品再靠cp。
   校验输入SHA/冻结产品目录，再生成新输出、完整metadata与全文件SHA，最后验证。未知
   真实镜像/Secret继续null/blocked。保留实际binary/HTML的构建sourceRef=4bc09d3与元数据，
   不重新贴新HEAD；封装实现的真实commit另记packagingRef。productTrees写实际tree hash。
   程序自己执行产生的新包必须也能通过原12项，且保留自身可追溯副本/重建入口。
2. **使用冻结的Nginx配置和相应启动约定。** 当前context自行写的精简配置破坏/lab/：
   真实JS和identity-config.json请求都变成200首页，缺失JS也200，healthz也是首页。
   从冻结 `deploy/lab-portal-candidate/nginx.conf` 复制，hash必须与HTML metadata里的
   1201c23d…一致；runtime Dockerfile保留适配root html的 `nginx -p /usr/share/nginx/ -g
   'daemon off;'` 启动，USER101、8080、只读根/临时路径与冻结来源一致。别改HTML/metadata
   hash去适配错误配置。使用实际发货context和HTML验证/lab首页、JS exact body、公开JSON、
   缺失asset404、healthz=ok；测试固定source配置却发货另一份不算通过。
3. **README给可用命令。** 当前heredoc有Path(.)/lstrip(* )等语法错误，引用不存在脚本。
   用标准 `sha256sum -c SHA256SUMS` 或正确带引号的Python校验，给真正package-release.py
   的完整source/frozen/artifacts/output调用。明确哪些命令在包根、哪些依赖已核验的源码根，
   每个文件/路径真实存在。写四个context的build/export/import/核验准确命令；bootstrap/
   Secret/UUID/Home等联合步骤的来源/前置门槛明确，未获授权不执行。用写文件API/受控
   literal避免shell剥离引号，提交前做AST/bash语法检查；不能让管理员现场修示例代码。

编译器/builder缺失仍可以blocked，源代码与制品不需重编。本轮不是增加新业务需求，而是
让R9已要求的可重建上下文和已审查配置真正可执行。不要重跑旧服务/身份全矩阵。

## 本轮实际验收命令

先提交封装实现，确保用于正式重建的source工作树干净。直接用中央QA，--source指你的
干净工作树（不要因复制QA引入未提交文件又关掉dirty检查）：

```sh
python3 /home/jay1an/coder/development/scripts/review/r9-release-probes.py \
  --release /本次新包
python3 /home/jay1an/coder/development/scripts/review/r9f-execution-probes.py \
  --release /本次新包 \
  --source /home/jay1an/coder/worktrees/w1-platform-storage \
  --artifacts /home/jay1an/coder/target-r9/release-4bc09d3-20261116T130510
```

第二个程序会真正执行包内打包器，并对重建结果再跑12项，随后运行发货Nginx配置的本机
HTTP检查；源/target目录与探针ROOT不同无妨，产品对象在共享Git库中可核对。不能修改探针
判据。当前证据在中央target/review-round9f/execution-71b2fda4/review.json。
Nginx用已存在的用户态binary，只证明路由/布局；真实容器运行保持未执行，如实记录。

交W1-R9E.md、实现commit、新目录准确绝对路径、实际重建输出及结果。R9基础制品和旧包
保留；原W2/W3/W4不派工、不自动发消息。无root/sudo/管理socket/系统服务/集群写/
server dry-run/真实账号库/NFS/配额/镜像push-import/DNS-正式TLS-网关变更授权。
原4320已到期，不恢复历史演示/4190、不另起候选。
