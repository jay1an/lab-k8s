# 原W2 R31J：给真实准入Decision补可信个人盘事实

沿用原工作树/分支，不新开worker/子agent，不自动联系其它会话。先读中央 docs/reports/COORDINATOR-R31H-REVIEW.md 和 W5-R31H.md。当前候选产品冻结15efad4，尚未部署；只修这条准入链，不返工已过的CLI/遥测/前端/旧矩阵，不root/读真实Secret/账号/库/集群/NAS，不启停现有工作区或改用户文件。顺带本地Git提交，不推main/构建/导入/部署。W1/W4无任务，W5等这两项修完再一次短复验。

## 已确认的问题

W5找到真实POST /internal/v1/admission/decide缺constraints.home_claim，统筹已用完整注册的Longhorn Home（含identity表、namespace/claim、UID/GID、class/CSI）再次复现。Store.Decide已读取这份Home，但allow只带普通volume_claims，Runtime无法强制个人盘挂载或注册UID/GID。

## 最小修复

从已校验owner的真实Home/不可变identity记录产出home_claim、home_uid、home_gid、home_class（必要时home_volume），明确放入实际admission/decide的constraints并同步契约；不可只补workspace/admit的Terraform helper回复。不能从用户标签/请求/普通allowlist首项猜身份，不能凭空造UID/class。
允许答复须有可用的可信Home约束；必要注册事实缺失/冲突应拒绝，不返回会让Runtime跳过Home规则的半份allow。旧NFS兼容要保留：空storageClass对静态NFS可能合法，按后端/注册事实处理，不能把所有Home强写Longhorn或改库/配额来迎合测试。本人Home+批准的models/datasets只读同时存在时仍应允许，public_volume_claims既有批准配置不返工。
不加迁移、不重配Home、不改额度/身份服务；只改Policy相关源码/契约和必要的针对性合成测试。

## 中央复现

```bash
python3 /home/jay1an/coder/development/scripts/review/r31j-admission-review.py \
  --policy <你的树> --runtime /home/jay1an/coder/development
```

全部隔离回环PG/合成身份。当前Policy Home事实目标失败；Runtime另有W3的前置筛选缺口，完整脚本暂不全绿是预期，别改W3产品或放宽断言。你的部分必须让真实回复携带完整已注册事实，错误UID/缺Home负例才能实际命中。
补已注册Longhorn、保留旧NFS、缺注册事实/错owner/UID冲突的必要目标，不把全部测试默认伪造READY或UID。报告 docs/reports/W2-R31J.md，列ref与实际响应字段；先交字段契约供W3消费，最终两人一起过真实闭环。
