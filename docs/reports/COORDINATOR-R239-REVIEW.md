# R239 · 额度精度、手机保存反馈和程序回退

2026 年 12 月 28 日，UTC+8。R234 至 R239。先更新 Policy，再更新门户。数据库保持 0043，工作区、网盘和磁盘绑定沿用原配置。之前的多人编辑、磁盘归属、双卡训练、论文材料和发布记录见 [R233](COORDINATOR-R233-REVIEW.md)。

## 用户能看到的变化

| 场景 | 修复与验证 |
| --- | --- |
| 申请、查看或调整 CPU | 原显示会把 0.25 核写成 0.3 核，管理员输入 1.001 核也可能被拒绝。现在按整数毫核计算，0.25 核显示原值，1.001 核保存为 1001 毫核 |
| 工作区申请小数 GiB | 1.003 GiB 在原申请和实际工作区之间相差一个字节。前端、Policy 和工作区现在都得到 1,076,963,050 字节。按 [Kubernetes 调度计量](https://github.com/kubernetes/kubernetes/blob/v1.36.6/pkg/scheduler/framework/types.go#L969-L977)和 [Quantity.Value](https://github.com/kubernetes/apimachinery/blob/v0.36.6/pkg/api/resource/quantity.go#L763-L772)向上取整 |
| 手机调整额度 | 保存反馈留在按钮附近。320 和 390 像素宽度下使用键盘修改 CPU、保留内存并核对保存结果。其他管理员改过额度时先展示差异。新读取的值优先，晚到的旧请求不再把界面改回去 |

- [前端计算](../../web/lab-portal/src/lib/resourceUnits.ts)和[后端换算](../../services/lab-policy/internal/params/spec.go)使用[同一组边界用例](../../services/lab-policy/internal/model/testdata/workspace_sizes.json)。另对 64,000 个 CPU 输入和 1,024,000 个内存输入做了往返检查。
- 隔离验收通过 676 项门户测试、25 项接口联调测试。用真实 PostgreSQL 和两个浏览器窗口核对了[先保存、提示冲突、确认后重试](../../scripts/review/local/browser/member-settings.cjs)，依次返回 200、409、200。另有[保存后刷新](../../web/lab-portal/src/tests/admin-save-refresh.test.tsx)和[晚到响应](../../web/lab-portal/src/tests/async-confirm.test.ts)的回归用例。

## 上线核对

- 核对门户 46 份版本清单和 282 个带摘要的静态资源，预演回退。管理员和验收学生的 8 个页面在 320、390 和 1360 像素宽度下共 24 个现场场景通过。复核单卡、双卡结果下载及用卡归还。
- 切换前后核对工作区和网盘的 23 个卷声明、6 个运行实例，对象标识、卷名、节点、状态及重启次数的指纹一致。7 个账号的存储归属、6 块就绪个人盘的备份回执正常。现场没有替师生修改额度或重启工作区。

## 运维核对

1. [恢复程序分片](../operations/RUNBOOK.md#移出可重建的历史程序)和回退统一计入发布预算，现有分片不重复计入。现场内容上界 159.25 MiB，限制 192 MiB。预演补回 7 个缺少的分片，上界增加 5.25 MiB，使用已有版本回退则增加 0。核实本机 25 份 Policy 和 18 份 Runtime 离线程序。没有实际回退。
2. 三个可清退服务中，仅由零副本 ReplicaSet 引用的历史程序共 22 组，上界 96 MiB。现用的 3 组上界 12 MiB。两类都有引用，继续保留。该数值只表示程序内容估算，不代表 etcd 实际占用。
3. 01 只清理了本阶段两份临时演示目录，释放约 360 MiB，系统盘从 80% 回到 79%。[验收的 Go 编译缓存](../../scripts/review/README.md#临时文件与控制节点)默认改用独立数据盘的私有目录。没有清理历史部署产物或共用依赖。系统盘接近提醒线，需要继续留意增长。
4. 现场常规巡检 68 项通过。另在 16:32 至 16:46 之间分两次采样约 300 秒和 420 秒，累计 21,614 次 API 请求没有 5xx 或 429，etcd 提交 3,500 次无失败。4 条慢请求中有 3 条与定期压缩时间重叠，另一次跨命名空间读取 ConfigMap 用时 538 毫秒。时间重叠不能确定来源。继续按[控制面排查步骤](../operations/RUNBOOK.md)核对，未修改压缩、持久化或回退历史设置。

首篇正式论文回执、独立备份验证、01 的归档接收器升级、NAS 权限与校外实测限制见[当前状态](../STATUS.md)。

## 发布记录

| 组件 | 来源和验收标识 |
| --- | --- |
| 后端组合 | `r234` |
| Policy | `0bae844df4ae`，二进制 `e8a171c17f40` |
| Runtime | `835eb180d5ee`，二进制 `dce60caa418e` |
| 门户 | `ad0b1dfdb2c4`，`portal-r235-a5c304096cab` |
| 账号后台 | `30566b30b9de`，清单摘要 `8431333007bd` |
| 网盘扩展 | `lab_exchange_dav` `a4c2235a647b`、`lab_papers` `25e970ef5020`、`portal_link` `a4c2235a647b` |
| 实验盘文件服务 | `94216205f9b5`，二进制 `0514f62e2a67` |
| 独立项目文件服务 | `d03b6bb0917d`，二进制 `15d8fd23d8d8` |
| 显卡遥测 | 采集 `84c521e118ef`，二进制 `662c44047b12`，读取 `8b15a64a5bda`，二进制 `33cec9d2b533` |
| 镜像目录 | `workspace-images-225acd3b3aed` |
| 工作区模板 `lab-cpu-small` | `0f93e79f-b9d1-455a-9f6e-aa674db73886` |
| 工作区模板 `lab-gpu-t4` | `74e6c352-b3ba-4f45-8ea1-78ad86f27073` |
