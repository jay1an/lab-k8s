# R50 第六轮 · 本地合流与准入预检通过

2026-12-19，中央 796a0d17。合入 W1 478bf955、W3 b098def3、W4 abaf7a33。38 个变动文件逐一对照工作树，W1 的 systemd 文件与中央已有修正相同。保留 W5 及旧前端修改。未推送或上线。

## 复测

- W1 六组单测与 systemd-analyze verify 通过。Runtime 全量 Go 测试通过。W4 Go 和 18 项 Python 测试通过。
- 上轮四个阻塞项均已复测。初始化接受约定的 generation 标签，DAV 支持从 Pod 继承绑定 UID/GID，错误代次和未配置镜像均被拒绝，Kubernetes 服务端编译 webhook CEL 通过。
- 旧组合测试因未提供可信 DAV 镜像而被新版规则拒绝。统筹只更新测试输入的合成摘要、PVC UID 和句柄。中央组合 9/9，保留未配置镜像的独立拒绝用例。
- 新增 DAV 控制器链测试，使用 W4 模板和本地模拟 Kubernetes API，经 Handler.Review 检查 Deployment、ReplicaSet、Pod。调度器获准 binding，发布者被拒绝。合流后使用原样清单及服务器默认化清单分别通过。测试按 W3 模拟账号替换合成 owner UUID。
- Kubernetes server dry-run 验证 webhook、Role、RoleBinding、Cloud 出站策略、初始化 Pod 及 DAV Deployment。命名空间定向测试区，Cloud 策略只做 dry-run。确认无试验对象留存。正式 Cloud 4/4，两个工作区 1/1，4 个 home 均在 30 小时内备份。

## 合流后复现

前两条命令仅使用中央 HEAD 隔离归档。第三条还需已授权集群上下文，仅请求服务端 dry-run。

```bash
bash scripts/review/r50/combine.sh --central
bash scripts/review/r50/pilot.sh --central
bash scripts/review/r50/pilot.sh --central --server-dry-run
```

## 正式启用前

服务端验证了对象格式和现有准入规则。新 webhook 未注册，候选 handler 在模拟 API 上运行。真实权限、调度、卷供应和撤权清退仍需隔离试点。不得直接应用使用示例摘要和空 caBundle 的清单。

部署前核对两个发布身份的配置。当前 handler 配置一组 exchange-publisher 并另接受 runtime，测试中使用同一个模拟发布者；候选 Role 仅负责初始化，DAV 需要独立的受控授权。还需复核卷进入 ready 或撤权后的合法控制器更新和清理，当前 PVC 校验要求 pending，UPDATE 的 UID 对比未实际区分旧对象与新对象。保留已绑定数据，不依赖删除回退。随后验证真实镜像、TLS、交换区独立日备与恢复、正式网盘及 Coder 生命周期。当前未开通学生交换区。
