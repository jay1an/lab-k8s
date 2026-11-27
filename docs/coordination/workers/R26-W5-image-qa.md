# 原 W5：先并行独立验R26镜像

不新增worker/分支，沿用原QA环境。现在只验固定镜像，不等W3；W3产品修订和W4文案是
另外两条并行任务，最终联调等统筹给同一ref。不要提前把本报告写成R26整体通过。

镜像来源W1 ref9220f1c，中央已合608cfa3；handoff
`/home/jay1an/coder/development/target/review-r26/image-handoff.json`。实际OCI：
`/home/jay1an/coder/target-r26/cpu-dev-diag.oci.tar`（1745814528 bytes），manifest
`sha256:9dac23335e7a9af7548a2cb70b8f88d96145dcb372a710a3d20ac0596a764737`，
config ID3b6ad56f，缓存tag `lab.local/cpu-dev-diag:r26`，linux/amd64、默认USER1000。
不重新下载、不做整包SHA；只核原生OCI引用/平台并复用缓存。

W1已在非root UID31011/31012跑工具，但**没有真正强制只读根**，ping仅在自己的私有netns
`ping_group_range=1 0`下失败。统筹已普通身份读取实际K8s Pod：`ping_group_range=0 2147483647`。
不需要据此修改主机；不得加NET_RAW/NET_ADMIN/privileged给应用容器或放宽noNewPrivileges。

请在自己拥有的rootless用户/私有网络命名空间内按实际运行约束验证：
- UID/GID31011与31012；根确实只读（试写/usr等要失败）、应用capabilities全drop、无提权；
  仅自己的空Home和tmp可写，既有镜像/他人文件不改。
- ip addr/route/ss、DNS工具、Python/虚拟环境、VSCode、Jupyter和三Agent版本/可执行性。
  防止运行工具触发在线升级或读取真实凭据。
- 私有netns按实际Pod的组范围设置（仅你自己的netns，应用无管理能力），实际loopback
  ping通过；区分工具执行失败、socket权限、无网络/策略。若file caps触发exec问题给最短
  复现，不为过测试加应用权限。不得把loopback成功写成PC/跨Pod/外网已通。
- Home写入/同UID重启容器后保留，系统层不可写；只用自己QA文件。所有进程/container
  terminate/kill后wait，清理仅自己创建的命名对象，保留缓存/OCI。

可参考现有 `scripts/review/r11-readonly-image.py` 的普通用户Buildah namespace+runc只读根
方案并适配workspace镜像；不要执行它的旧Keycloak场景或复制旧证据。只读根是运行配置，
不能由Dockerfile USER或buildah普通run推断通过。

输出 `docs/reports/W5-R26-IMAGE.md`：固定镜像引用、两UID/实际约束、实跑命令/证据绝对路径、
pass/fail/blocked和边界。缺能力就如实阻塞，不把mock/未执行写通过。禁止sudo/主机sysctl/
真实节点导入/集群/真实账号/Secret/个人文件/工作区启停，不动`.kube/`和旧W5报告。
