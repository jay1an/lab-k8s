# 原W3继续：先闭合Go Webhook小缺口，再修实际catalog与类型接线

沿用原分支/工作树，先合入中央review tag，读 `COORDINATOR-R15.md`。静态CEL默认字段修正已经由统筹真实v1.36.6 API复验5/5：正常Pod/Deployment/Job通过，非compute/replicas2被对应VAP拒绝，4个临时策略对象已清理。保留已过修正，不重写CEL或扩张568行自制解释器；自制子集不是官方CEL测试证据。单YAML修正无需重建Runtime，下面真实Go修正完成后统筹只构建/导入一次。

## 最优先小提交：Webhook UPDATE语义

中央 `internal/admission/coordinator_r15_update_test.go`：CREATE无nodeName通过、CREATE指定node拒绝、UPDATE换node拒绝都正常，但**已调度Pod保持原nodeName的UPDATE仍被Go StaticViolations无条件拒绝**，和你修好的CEL相矛盾。修整个实际Handler流程，从API提供的oldObject/operation核对原节点/原受管身份和关联，合法原节点更新通过；不能简单清掉nodeName或在所有UPDATE放过。跑中央四子例及现有create/security测试。完成即小提交 `W3-R15F-A.md` 报统筹，不等GPU/前端大功能，便于先推进CPU。

## catalog与升级接线

统筹离线init及原Terraform gate 5/5通过；但是用你自己的 `profiles/environment-catalog.example.yaml` 输入console报Invalid value：key `cpu-vscode-web-4.145.2`含点，而新变量只允许DNS label。console exit还是0，不能只看exit码宣布通过。修例子/校验/入口一致性，用实际参数执行plan/test并检查diagnostic，不只validate空变量。

创建参数environment被写成mutable=false，已有工作区无法按文档直接改环境重建。提供可实际执行的停止→确认release→选择新版→重建同Home路径（可用明确新工作区迁移方案，但文档/UI不能声称原实例可更新而接口不支持）。保留不能任填image/namespace的限制；添加固定catalog中选v1/v2、非法选项拒绝及停止释放条件的功能测试。

当前catalog是手工静态map，没有读取W2 published/deprecated/revoked状态，也未把环境版本写可信binding；不能称“按W2契约接通”。和W2先对齐增量wire，发布/登记固定官方template/version+environment version+image，拒绝已撤销的新建/重启，deprecated按设计既有重启/新建区分。修实际联合入口使catalog/default能够完整传入，参数名、有效默认值和文档示例确实可执行；仍使用既有缓存/CA/三providers，不重下。

## GPU接线

按W2新的类型请求/授权/binding/decision完整wire做Runtime/模板消费。GPU>0时需要实际可信型号、显存规格、整卡数量与所选节点匹配；缺型号约束不能默认all。注意当前Review先用空Constraints做cheap static screen，不能简单让任何空Constraints都拒绝GPU从而挡住后续有效backend verdict；严格型号检查放在有验证结果的阶段，并有有效类型允许/错类型拒绝的真实Handler测试。初期只支持已验证同型节点，混卡不伪装精准分配。

不改W1/Policy/Portal或统筹home_ops、rotate工具，不root/集群/真实库写。第一阶段小修先报，后续报告 `W3-R15F.md` 明确真实CPU仍待统筹，不写“完成CPU”却只有文档。
