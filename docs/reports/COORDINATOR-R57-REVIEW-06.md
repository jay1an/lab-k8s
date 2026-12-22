# R57 第六轮验收 · 2026-12-22

W1 0037a560、97ad4872 验收通过。中央 bfa4d89f 合入 45f80b1d..97ad4872，逐文件比对，提交 fbe55c4f。未发布，未改 main。

- 临时组合与合流后重新导出的代码各跑一次 joint05.py 十例。all、cpu、two、cold、wrong-target、wrong-cri、tree、config-id、default-ns、wrong-id 全通过。隔离 PG16、W3 回环 HTTP 和真实 W1/W2 进程，节点工具与 Coder 用替身。已改用 images list，CRI ID 对照配置摘要，探测默认使用独立命名空间。生产入口不再选择 file/fake。
- W1 Python 7 项、Terraform 离线模拟 32 项和 CPU/T4 渲染通过。合流后 PG16 上 go test ./... -count=1 -v 顶层 251 项通过，无跳过。W3 unittest 19 项通过。门户 npm run typecheck 和 npm test -- --reporter=dot r57 r53-workspace-catalog 39 项通过。未做现网浏览器测试。
- 只读现场核对四台节点 Ready。r44qaabf396 通过 Coder 和 Policy 身份检查，唯一 CPU 工作区已停止。两台 T4 的非交互 SSH 均拒绝，未操作真实节点缓存。

## 单账号试点准备

在 lab-control-01 中央目录运行以下命令，按终端提示完成两台节点 SSH 与 sudo 认证。

    python3 -IB scripts/operations/r57/node_check.py --check-nodes

仅使用本地生成的随机标识匿名 OCI，验证两台 T4 的冷导入、manifest、配置 ID、CRI 完整引用并移除本次匹配的临时引用。不会运行镜像。仅本地样本校验与模拟远程命令、清理已验证。真实结果待回传。

正式入口仍关闭。Policy 的个人镜像开关作用于整个服务，计划独立试点实例仅允许指定账号及审批管理员，验证第二账号被拒绝后再进行真实审批、工作区启动、重启及撤权。节点样本通过不代表正式账号已开放。
