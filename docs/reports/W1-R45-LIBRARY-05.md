# W1 R45-05：首次创建挂载与受控回退

- 工作树 `/home/jay1an/coder/worktrees/w1-platform-storage`
- 起点 `e9351d16`；产品/测试/证据提交 **`b6cdbd27`**（本报告另行提交）
- 仅改 `deploy/platform/nextcloud/library/` 与本报告；未 sudo/现场/NAS/中央写

## 1. 复跑命令与结果

```sh
cd /home/jay1an/coder/worktrees/w1-platform-storage
qa=/home/jay1an/coder/development/scripts/review/r45
python3 -B "$qa/cloud-provision.py"
(cd deploy/platform/nextcloud/library && python3 -B -m unittest -v test_provision)
python3 -B "$qa/cloud-first-mount.py" </dev/null
```

```text
cloud-provision.py: Ran 2 tests ... OK
test_provision: Ran 6 tests ... OK
cloud-first-mount.py: Interrupted GET member/nonmember [404, 404]
                     After retry GET member/nonmember [200, 404]
                     New mounts rolled back: True
provision_integration_test.py: exit 0 (actual OCC mount options apply/rollback)
```

证据：`deploy/platform/nextcloud/library/evidence-r45-first-mount-05.txt`、
`evidence-r45-provision-04.json`。

## 2. 首次创建范围

- 新建挂载不再以“无适用范围”创建；先创建唯一 `lab-library-provision-*` 空组，使用
  `files_external:create ... --applicable-group=<临时组>`。
- 创建后回读：源、挂载 ID、applicable groups 仅临时组、无 applicable users；随后设置并回读
  readonly/no sharing/change check。确认目标 `lab-students` 组存在后，才加入目标组并回读；
  确认目标组仍在后才移除临时组并删除临时组。
- 任一步失败/中断均不会出现空适用范围：临时组为空，挂载不向任何账户开放。状态在创建前
  保存 temp group/挂载 intent；重试识别已有挂载并继续，不会重复创建。
- 中断测试真实 HTTP：student1（成员）与 student2（已移出组）均 `[404, 404]`；重试后目标组
  生效为 `[200, 404]`。

## 3. 回退校验与读回

- 回退前逐项验证 state 中 created mount：必须有 recorded mount ID；当前 ID 对应对象的
  mount point 和 datadir 必须匹配；同 ID 不存在但同名不同 ID 存在视为替换并拒绝；未记录
  ID/来源变化均停止且**不删除任何挂载**。未确认的临时组、非本工具挂载不触碰。
- 仅对验证通过的 mount 使用本版本 OCC `files_external:delete <id> --yes`，删除后回读 mount
  列表确认 ID 消失；若同名挂载随后出现则报错，不删除替换对象。
- 选项回退仅作用于记录的 mount ID，并校验名称/源；同 ID 不存在时若同名替身出现则停止。
  删除/恢复命令返回值检查；临时组仅在空且确认后删除；只移除本工具创建的空目录，用户文件
  保留。重复回退幂等。
- 新增单测覆盖：同名替换、来源变化、未记录 ID 均拒绝回退且保留对象；成功回退后连续第二次
  回退成功；已有挂载 readonly 失败重试及选项恢复。
- 真实隔离实例已有挂载：初始 `false/true/0`，apply 后 `true/false/1` 且公共 PUT 403，
  rollback 后读回恢复 `false/true/0`。

## 4. 未通过/现场待验

1. 真实 NAS NFS 挂载、服务账号 ACL、真实 `files_external:create` 临时空组清理需现场验证；
   隔离实例使用临时本地卷。
2. 真实 Nextcloud 容器 OCC 路径、实际 provider 组 ID、数据目录属主/权限未现场执行。
3. 真实 Coder 工作区 `/datasets`、`/models` 物理只读视图未测；本轮只验证 Nextcloud 挂载。
4. 未在真实环境创建/删除挂载或组；真实 `files_external:delete --yes` 的交互行为以隔离
   OCC 实际通过，生产仍需统筹确认版本输出。
5. 发布器/公共库 DAV 测试未重跑（本轮未改其代码），沿用 `evidence-r45-library-03.json`。
