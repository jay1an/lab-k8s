# R49 第三轮合流和隔离验收

2026-12-18，中央基线 c77621ca。工作树均无待提交修改。按任务路径合流到 6bb76609，逐目录 git diff 与下列提交相同，保留 W5 的未提交文件。未推送或发布。

| 交付 | 复核提交 | 单测 | 关键结果 |
|---|---|---:|---|
| W1 备份及挂载计划 | e808de4f | 5/5 | 非空快照缺失文件清单时拒绝恢复，目标不可见 |
| W2 身份 | 3ff4f1ab | 14/14 | 状态严格校验，字符串 false 不能解除停用 |
| W3 访问适配器 | 5d437122 | 16/16 | 默认关闭时拒绝取文件，拒绝指定他人根目录 |

合流前通过 4 个重点复测和原 15 项联调。合流后中央复跑通过。从 6bb76609 归档的独立目录加两项中央联调测试，单测 35/35，联调 17/17。CLI 合成配置默认关闭。复现方式为在中央根目录运行以下命令。

```bash
set -e
for z in deploy/platform/exchange deploy/coder-candidate/r49/{identity,access}; do
  (cd "$z" && python3 -IB -m unittest discover -s tests)
done
python3 -IB scripts/review/r49/joint.py
```

新增 test_adapter_roundtrip 验证两人同名中文路径分片写入、各自工作区读取，一人删除后单独恢复，撤权不影响另一人，关闭再开后旧会话失效。test_nas_mapping_gate 用合成证据复现 UID 均为 99 且互相可读写的条件，验证不允许发布。现有 Coder 个人卷另行执行 home_daily.py --fresh，4 卷均通过。

## 边界与下一步

验收范围是 SQLite、临时文件、授权与挂载计划。身份变更由夹具传递，尚未完成在线同步、真实 WebDAV 或工作区挂载。下一步准备独立 NAS 导出，以两台计算节点的不同合成 UID 验证互拒读写、root 限制、网络隔离、配额和恢复。保留既有导出及数据。部署时显式指定独立 restore_attesters，省略时默认沿用普通可信来源。仅传入严格布尔配置，适配器开关仍使用 Python bool 转换。必须检查 verification.publishable，不能用生成 CLI 退出码代替发布判定。
