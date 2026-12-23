# R66 与 R67 首次登录和网盘跳转

2026-12-24 新加坡时间。R66 门户 `9e52977a`、发布脚本 `7f01d2e8`，静态资源 `portal-r66-853100d9ad83`，前一版本 `portal-r65-884ef33c118f`。R67 登录外观与验证 `0512cb3f`。现用门户见[当前状态](../STATUS.md)。

## 从学生视角复现的问题

用空白浏览器打开工作区里生成的训练链接，门户会把首次访问显示成“会话已过期”，登录后项目和参数丢失。首次从门户访问网盘资料库时还会回到仪表盘。进入统一登录能看到内部名称，重置页在 320 像素宽度下有横向滚动。

- 门户只保留一个统一登录按钮。首次登录、会话确实过期和手动退出使用各自的状态。
- `lab train` 的链接在学生点击登录时验证。只在本标签页的 `sessionStorage` 临时存一份规范化参数，最长 10 分钟。登录跳转使用一次性关联编号。恢复时再次校验并清除，只有填写表单的效果。未使用这个入口、超时、浏览器禁用存储或切换账号时，不能依靠它保存编辑中的内容。不能把密钥或密码写进训练命令。
- “我的文件”“我的实验文件”“公共数据集”“公共模型”只跳到固定站内路径。实验室站点经现有 Nextcloud 身份提供方 1 返回目的地，已有会话也可直达。原门户标签页保留。无网关、挂载与角色调整。
- Keycloak 26.8.2 使用自带 `keycloak.v2` 登录主题，展示“实验室门户”。保留原 realm、issuer、客户端和登录流程。当前没配置 SMTP，在中文和英文的密码重置链接、标题、说明中提示联系管理员。原生表单仍在，未发送邮件，也未改动账号密码。

## 复查和回退

1. R66 的 366 项门户测试通过。Chromium 实际走统一登录，检查手机与桌面。四个网盘目标分别以首次访问和已有会话验证，每轮一个账号只填一次登录表，核对返回 Coder 和 Cloud 的都是验收学生。检查原页、返回门户、项目与参数恢复，登录跳转中未包含训练命令，没有自动提交任务。
2. R67 先在隔离的同版 Keycloak 中验证主题、本地化和两种回退。上线时只提交两项外观与中英文各三条文案，复查其余 realm 设置及部署代次不变。验证中英文、明暗外观、键盘、显示密码、重置页及返回。用专用账号再做真实登录和网盘跳转。网盘五个身份、114 组顶栏与 38 组业务页面复查通过，未写入正式论文或公共资料。
3. 登录复查用 `scripts/operations/r67/publish.py --verify`。以后邮件服务开通、确认可用后，用 `--remove-mail-note` 仅移除这六条文案。`--restore` 同时恢复原显示名和主题。若运维人员已手动编辑，程序会停止。无需覆盖整个 realm 或重启服务。依据为 [Keycloak 主题](https://www.keycloak.org/ui-customization/themes)、[本地化](https://www.keycloak.org/ui-customization/localization)、[管理 API](https://www.keycloak.org/docs-api/latest/rest-api/index.html)和[在用版本的配置更新逻辑](https://github.com/keycloak/keycloak/blob/26.8.2/model/storage-private/src/main/java/org/keycloak/storage/datastore/DefaultExportImportManager.java#L740-L832)。

证据保留在本机 `target/r66/{before01,all02,publish-live01,live-datasets,live-files,live-models}.log`、`target/r67/{trial-05,live01,cloud-identity01}.log`、`target/r60/r67-identity01.log`。正式版本的检查入口见[当前状态](../STATUS.md)，历史发布脚本不对新版本执行切换。
