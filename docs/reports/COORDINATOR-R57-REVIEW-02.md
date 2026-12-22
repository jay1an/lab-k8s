# R57 第二轮中央验收 · 2026-12-22

中央 b4875ca8，组合目录 target/r57-inspect02。叠加 45f80b1d..43937176、00edca6e..eb55fd7b（跳过已合入的 0030/0032）、b7b15760..b66c26bb、0b1a7856..4c385ff1。310ce76b 仅合流 W3 与 W4，已逐文件比对。生产没有部署或试点。

## 通过项

- 临时 PG16 的 Policy 原套件 247 项。额外 contract02.py 独立重放，错配镜像被 403 拒绝，正确引用准入通过，CPU 型号不再是 null。
- Terraform 离线 mock 32 项含第一轮中央 stop 回归。W1 Python 5 项。W3 19 项含自动仓库导入、重启、撤销和重复上传。W4 类型和候选生产构建通过，240 项通过、17 跳过。合流后中央再跑 W3 19 项、门户 4 文件 33 项均通过，个人镜像入口由 capabilities 控制。
- 这些结果没有验证节点实际缓存。W4 的点击复测是本地组件测试。候选构建不能当作发布产物。

## 联调阻塞

1. scripts/review/r57/joint02.py 连接临时 PostgreSQL、W2 HTTP 和真实作业二进制、W1 CLI、W3 回环 HTTP 与小型 OCI 文件。身份为模拟 Coder，末端 probe/node 是固定测试替身，未执行镜像。默认访问 W2 内部监听，创建、分块、完成均成功，随后 checking → failed，W3 未收到内容 GET。serve.go:62 把作业路由挂到 PublicHandler；main.go:335 的 parseTokens 也拒绝所需角色。
2. 只在此回环实验中令 QA_PUBLIC=1 验证原因。下载 200、摘要正确，pending 时 Jupyter=true，ready 与 admit 时却变为 false。W2 GetPersonalImageJob 缺少能力字段，W1 默认 false，W2 又覆盖 probe 结果。还需修复租约完成与镜像状态分开写、部分错误被忽略的问题。禁止用公共监听作为部署方案。
3. W1 executors.py 需要外部 LAB_R57_PROBE_HELPER 与 LAB_R57_NODE_HELPER，当前无实际实现。已下载文件未传给执行端，准备阶段仅发送 ref/digest/nodes；临时下载未见清理。不能据此验证真实启动。
4. 用 scripts/operations/r54/online.py 的 build(name) 从已有本地材料生成两份活动版本副本，在内存中调用 render_r57.patch_main。CPU 和 T4 的内嵌 lab_env_digest_hex 仍从 local.workspace_image 取值，T4 还无条件校验原官方摘要。传单独的 template-env 文件不能更新已内嵌的表达式。

## 复现

仅在个人临时组合目录 Z 中使用。导出中央 310ce76b，加上 W1、W2 本轮上述增量，排除 0030/0032。用临时 PG16 独立 Unix socket 设置 LAB_POLICY_TEST_DSN，禁用外部 Go 下载。测试生成器依赖本轮 W2 测试源锚点。工作树有变化时提取等价独立用例，保持断言。不要复用生产库。

```bash
export Z="$PWD"
cd services/lab-policy
QA=/home/jay1an/coder/development/scripts/review/r57
python3 -B "$QA/contract02.py"
go test ./internal/httpapi -run TestR57SecondContract -count=1 -v
python3 -B "$QA/joint02.py"
```

下一轮通过条件为内部监听全流程、保留能力、租约竞争、真实可部署执行端及活动模板副本通过，然后才安排隔离节点验收和单账号试点。W3、W4 不重复派工。
