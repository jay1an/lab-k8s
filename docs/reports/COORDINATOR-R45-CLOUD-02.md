# R45 网盘第二轮复审

2026-12-14。接续[上一轮](COORDINATOR-R45-CLOUD-LIBRARY.md)。独立登录并比对 OIDC subject 后，r8-admin 的 admin、lab-library-admins、教师组均存在，r45-teacher 只有上述三组中的教师组。未收到存储盘点输出，旧挂载授权及 watcher 交接目录待现场确认。

W4 d7591c22 已合入 b32888fd。中央保留原导航，只引入 cloudDriveConfig。网盘入口定向测试 3/3、类型检查、新域名生产构建及包检查通过。没有部署。W3、W4 暂无任务，W5 等公共库和论文合流。

| 可并行任务 | 中央复核 | 决定 |
| --- | --- | --- |
| [W1](../coordination/workers/r45-cloud-02/W1.md) 70a13f27 | 7/7。第一次刷新失败后重启无重试，目标文件 0600，跨身份可读性未证实 | 暂缓合入，补刷新恢复与真实网盘验收 |
| [W2](../coordination/workers/r45-cloud-02/W2.md) bd7b22f7 | 3/3。追加文件后确认返回 409，第一批目录已多出 b.pdf。静态令牌模拟未覆盖实际身份生命周期 | 暂缓合入，补批次隔离及实际接入 |

[追加回归](../../scripts/review/r45/cloud-regression.py) 在对应工作树使用合成临时目录运行，命令见各自任务。未写入 NAS、历史论文或线上挂载。后续由统筹核验现场 NAS 读写身份、工作区只读同源和教师批准后 watcher 交接。
