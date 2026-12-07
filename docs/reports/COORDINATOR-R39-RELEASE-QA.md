# R39 · 正式双卡候选复核

2026-12-07。固定候选 `0ef48c89fdff3883b6f3a52fdab9d7891036182d`，合流 W2 `9612949/8db091d`、W3 `3c53d27/7868878`。现场默认模板仍为单卡。

W5 已完成，最新结果和发布前检查见 [发布准备](COORDINATOR-R39-RELEASE-READY.md)。

- 隔离 PostgreSQL/HTTP 复测账号标准 GPU 上限 4 与等级授权 3 的 Runtime 投影为 4，2+1 账本、第四张拒绝、停止释放及旧型号授权兼容通过。统筹合流时保留原有重复授权和释放复用测试，并保留新投影测试。Runtime 配额渲染和 GPU 准入目标测试通过。
- 正式 `lab-gpu-t4` profile 的 Terraform 7 项和两个打包测试通过。无授权、超额度、服务端拒绝及字段不完整均出现预期 Policy 诊断。原不完整 fixture 是破损 JSON，改为缺少 `home_claim` 的有效响应并要求明确诊断后通过。
- 现场只读核对回退到现有 `lab-gpu-t4` 活跃版本 `1e23c016-a61c-46ce-be13-5f662bef7b97` 与 `gpu-t4-pytorch` 当前单卡环境登记。统筹更正了发布资料里曾指向两卡试点配置的回退项。

证据在 `target/review-r39-coordinator/` 的 `r39-release-policy.log`、`r39-release-final-template.log`、`r39-release-archive-path.txt` 和 `r39-release-rollback-readback.json`。W5 现在可按 [固定版本提示词](../coordination/workers/ROUND39-GPU-RELEASE.md#w5--现在可发) 验收。
