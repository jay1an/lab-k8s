# R74 交互式工作区联网与师生入口

2026-12-24，UTC+8。当前运行标识可用 `python3 -IBu scripts/operations/labctl.py versions` 对照。上轮见 [R73](COORDINATOR-R73-REVIEW.md)。

## 运行结果

- [交互式工作区联网](COORDINATOR-R74-WEB.md)已启用。验收账号先试用，再核对 5 个启用账号、1 个停用账号。正式 CPU 和 GPU 验收都通过 HTTP、PyPI、pip、魔搭及 Gitee Git HTTPS 测试。没有改变入站、独立训练或 VPN。实验室网络直连 GitHub 与 Hugging Face 曾超时。
- [网盘提速](COORDINATOR-R74-DAV.md)只在专用账号启用。原镜像提高到一核后，32 MiB 上传三次中位数 929 ms。学生网盘服务仍使用原上限，尚未验证新镜像与多用户并发。
- 门户对 4 个学生身份、3 个教师身份同步导航标记，平台管理员标记优先。普通账号保持原入口。新账号第一次登录或变更角色后按[值班手册](../operations/RUNBOOK.md)同步。门户只提供跳转，论文和材料全部留在 Nextcloud。
- [Nextcloud 论文应用](../../deploy/coder-candidate/r45/thesis/lab_papers/README.md)的“我的学生”按当前会话、组、有效绑定和账号状态过滤，仅返回展示姓名。同名记录保留。隔离测试覆盖撤销、无关导师、无权学生和同名账号。线上专用导师看到两位已绑定学生，学生接口不含名单。未读取论文内容或代人审批。

## 验收范围

使用真实 QA 账号与管理员检查门户预览及正式版的工作区、训练、磁盘、示例和管理页。无计算盘的导师工作台以模拟身份在 320、390、1360 像素和深浅两种主题预览，未代替用户登录已交付的试用账号。另用专用导师在真实网盘浏览器验证 390 和 1360 像素的审核及名单直达链接。新建论文页通过 6 种宽度检查。门户单元测试通过 438 项，跳过 17 项。运维测试通过 86 项。

## 发布标识

| 组件 | 版本 |
| --- | --- |
| 门户 | `portal-r74-6bee81b91f42` |
| Policy、Runtime | `bdc8743be543`、`3cef4c48e2a4` |
| 论文归档、门户跳转、网盘适配器 | `c30a37a2`、`1da2813e`、`222dc4f2` |
| 镜像目录 | `workspace-images-10ccaacee2c5` |
| CPU 工作区 | `aa0f6561-9ab4-4b77-833e-0ef3b5916d00` |
| GPU 工作区 | `0e453bc9-9a85-4fd5-9dc1-f17fc11fd76b` |
| 显卡采集和读取 | `662c44047b12`、`b281d8642d1e` |

[部署与回退顺序](../../scripts/operations/README.md)和[相邻版本](../../scripts/operations/r71/versions.py)均已更新。门户、角色展示、网盘与工作区联网可分步调整。
