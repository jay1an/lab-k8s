# R49 第二轮隔离联调 · 2026-12-18

中央 e5f9f1c3，W1 4061ff0e、W2 2eeab2f7、W3 e6f72beb 工作树干净，差异仅对应目录与报告。三棵树单测分别 3、12、15 项通过，原组合测试 10/10。新增 5 项后组合测试 11/15。脚本用 git archive 将三个已提交候选提取到临时目录，无生产写入。复现命令如下。

```bash
bash scripts/review/r49/combine.sh
```

test_lifecycle 通过。工作区写入中文路径，网盘删除后重写，两日快照独立恢复得到 v1 和 v2。手动同步撤权及重新授权后旧会话仍失效，新会话可读。另有 4 项阻止合流。

| 用例 | 观察 | 影响范围 |
|---|---|---|
| W1 test_incomplete_manifest | 从非空测试快照的清单去掉 files 后恢复未拒绝，按空列表返回 verified | 候选交换区恢复，不涉及现网 Longhorn 个人盘 |
| W2 test_invalid_status | 停用后传入字符串 false，bool 转换重新启用 | 本地身份登记，尚未接入 Keycloak |
| W3 test_closed_adapter | 默认挂载计划关闭仍能拿到会话并读出合成文件 | 离线适配器 |
| W3 test_wrong_root | A 的 WebDAV 计划接受 B 的 storage_id 作为根目录 | 配置生成错误，未验证有实际跨账号读取 |

未合入三个产品候选。返工见 docs/coordination/workers/r49-exchange-03。真实 NAS 现有导出 UID 合并问题仍单独阻断上线。01 运行 home_daily.py --fresh 四卷通过。
