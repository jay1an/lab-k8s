# R50 第三轮验收 · 暂缓合流

2026-12-19。W1 1f3aec92，W3 967092ef，W4 15060fdf。中央基线 79567394。W3 通过，保留当前提交等待 W1、W4。未发布，未绑定正式学生。

统筹复跑 W1 五组单测、Runtime 全包、Terraform fmt/validate 和四个 mock plan、W4 Go 及 16 项 Python 测试、bash scripts/review/r50/combine.sh 组合 8 项，均通过。以下现场与增补负例仍失败。

## 现场

试验 ex50-dd0305df41。两块独立 10 GiB 试验卷各有跨两个 T4 节点的健康副本。临时脚本使用 W1 BOOTSTRAP_SCRIPT，只把 /bootstrap 改为测试 Pod 的 /exchange。两账号各执行两次成功。W4 候选二进制拒绝卷根符合预期，但正确的 files 子挂载也报 data mount is the volume root。未进入本轮真实卷 Nextcloud 双向联调。

复核相同 PVC 下对照 Pod 的 /proc/self/mountinfo，以下仅截短了末尾挂载参数。两个子目录分别为 31011:31011、31012:31012，均 0700。两个根均为 0:0 0777。

```text
5484 5476 0:446 / /exchange rw,relatime - nfs4 172.21.65.149:/pvc-f4a948dc-a9ab-4a55-b2ad-83a1d044f0ae rw,vers=4.1
5695 5687 0:446 / /exchange rw,relatime - nfs4 172.21.65.149:/pvc-f4a948dc-a9ab-4a55-b2ad-83a1d044f0ae/files rw,vers=4.1
4507 4456 0:388 / /exchange rw,relatime - nfs4 172.21.229.120:/pvc-c162fe23-a0be-45c4-b484-3e5564de36f3 rw,vers=4.1
5300 5292 0:388 / /exchange rw,relatime - nfs4 172.21.229.120:/pvc-c162fe23-a0be-45c4-b484-3e5564de36f3/files rw,vers=4.1
```

独立备份演练在两端测试 Pod 直接写合成数据。停写后复制至内存暂存区，以 W1 backup_once 写 NAS 密文，再 restore_isolated 至新目录，拷回试验卷新目录后对端校验 4 个文件共 4,194,366 字节一致。未启用真实调度。临时资源已清理，确认两 PV 及 Longhorn 对象消失。两个原工作区 Running，原 4 个 home 备份均在 30 小时内。

## W1 增补复现

1. 在 tests/test_exchange_longhorn.py 的测试上下文生成已启用 candidate 和 observation。将第一行深拷贝，递归替换其中所有 posix_uid 为 32000，再同原 candidate、原观察调用 pod_plan。实测 command[4] 为 32000，原绑定是 31011。
2. 删除 observation.bootstrap 后生成 plan，expected.publishable 仍为真，带 policy_observation。常规 verify 会拒绝缺证据，但初始化预检也不能给出发布结果。
3. backup_once 接收只有 verified 和 state 的停写证据。按服务固定 daily 参数连续调用两次，第一份成功，第二次 snapshot already exists。服务 ProtectSystem=strict 也缺目标可写例外，未在宿主机启动。

[W1 修订](../coordination/workers/r50-exchange-04/W1.md)和 [W4 修订](../coordination/workers/r50-exchange-04/W4.md)可独立完成。下轮先复测上述反例，再恢复端到端验收。
