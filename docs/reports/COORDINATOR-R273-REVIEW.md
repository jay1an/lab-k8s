# R272 至 R273 管理员 GPU 用量

2026 年 12 月 31 日，UTC+8。候选版，尚未切换。

## 范围

[平台管理 → GPU 用量](https://coder.lab.apple1ab.site/lab/admin/gpu)分成集群实况和月度模拟积分。管理员可按学生、账号、使用状态和月份查账。普通用户仍只能查看个人账单。保留[上一轮真机计量与账号验收](COORDINATOR-R271-REVIEW.md)的三笔专用验收记录。不新建数据库表、采样任务、GPU 任务或授权。积分不影响调度。

## 隔离检查

- [数据库检查](../../services/lab-policy/internal/store/credit_overview_test.go)核对重复和重叠区间、双卡、分页、追加、免计、学生未登录和历史月份。月报与单人明细用同一计量规则。
- [权限与设备匹配](../../services/lab-policy/internal/httpapi/gpu_overview_test.go)及[页面检查](../../web/lab-portal/src/tests/admin-gpu.test.tsx)覆盖普通用户、停用和撤销权限、未知或过期的分配、遥测不全、数据源故障。设备和调用方身份必须分别通过核验。
- [浏览器合成数据](../../scripts/review/local/browser/gpu-overview.cjs)覆盖 320、390、1024、1360 像素窗口、亮暗主题、利用率和显存、分配姓名、排队原因、月报统计范围、预留和实际超额、搜索与跨月明细。合成结果不作现场用卡证明。

## 回退

先回退门户到 R271，必要时再将后端组合退到 R270。原有容器计量和个人明细继续工作。详见[操作顺序](../../scripts/operations/README.md#资源模板与模拟积分)。

## 发布记录

| 组件 | 来源和验收标识 |
| --- | --- |
| 后端组合 | `r272` |
| Policy | `3981ba6d45b0`，二进制 `b3de436bc375` |
| Runtime | `218ef7e192f8`，二进制 `66e5efd5309b` |
| 门户 | `e3e0e5b23016`，`portal-r273-8fbc07cd1bde` |
| 账号后台 | `30566b30b9de`，清单摘要 `8431333007bd` |
| 网盘扩展 | `lab_exchange_dav` `a4c2235a647b`、`lab_papers` `96312cf87975`、`portal_link` `2041ef77eb61` |
| 01 论文接收与 02 批量导出 | `archive.py` `bee18703886b`，回退版 `537be6b34807` |
| 实验盘文件服务 | `94216205f9b5`，二进制 `0514f62e2a67` |
| 独立项目文件服务 | `d03b6bb0917d`，二进制 `15d8fd23d8d8` |
| 显卡遥测 | 采集 `84c521e118ef`，二进制 `662c44047b12`，读取 `8b15a64a5bda`，二进制 `33cec9d2b533` |
| 镜像目录 | `workspace-images-225acd3b3aed` |
| 工作区模板 `lab-cpu-small` | `0f93e79f-b9d1-455a-9f6e-aa674db73886` |
| 工作区模板 `lab-gpu-t4` | `74e6c352-b3ba-4f45-8ea1-78ad86f27073` |
