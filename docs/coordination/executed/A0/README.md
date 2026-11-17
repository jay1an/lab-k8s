# A0已执行配置记录

2026-11-17（新加坡）已获用户确认并执行。这里是实际使用的**非Secret**清单和目录准备
脚本副本，供审阅/后续接线使用，不是再次执行的入口。对应 [A0验收](../../../reports/COORDINATOR-A0.md)。

- `a0-namespaces.yaml`：两个新候选Namespace。
- `a0-storage.yaml`：三个Retain PV/PVC，包括新PV名与host路径。
- `a0-postgres.yaml`：实际PG18.6 StatefulSet/Service，含备份卷挂载。
- `tools/root_prepare.py`：原目录准备代码，SHA与锁定操作包一致；依赖原包中的私有PLAN。
- `source.json`：原包路径、文件SHA和Secret的名称/key契约，无Secret值。

不要重跑create/目录准备/三库初始化，也不要用旧的默认模板替换已Bound的卷。
后续全平台合流必须保留本次的 `lab-candidate-r8-runtime` PV、
`lab-coder-official/lab-platform-runtime` PVC、新候选host根和PG备份挂载。

原执行包 `/home/jay1an/coder/target-r11/foundation-a0-v2` 内的 `evidence/` 保存实际授权、
root准备、对象UID、PG就绪、库owner、备份目录/校验和旧卷未变的记录；均为私有文件。
新库密码/Secret/SQL与真实备份不进入Git。后续操作须复用这些已有输入，不能重新生成覆盖。
