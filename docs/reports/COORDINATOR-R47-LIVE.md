# R47 正式发布与验收

2026-12-18 新加坡时间。门户和 Cloud 已在 02 发布。门户通用网盘入口进入 Nextcloud 仪表盘，点左上角应用菜单里的论文归档。学生 r22a、r22b 暂绑 r45-teacher。

- 先复现 R46 线上 HTML 和 JS 摘要。正式门户从 66aed2d1 构建，生产域名、运行时 IdP、禁用 fixture，元数据 verified=true，包检查通过。沿用 nginx 镜像、身份配置和旧 JS 兼容挂载，新增不可变 portal-r47-c26e752186b3。网关 HTML、JS、CSS 与构建一致。
- 先校验整个线上论文应用与 c9e27de6 一致，原子切换 66aed2d1 的 JS 和 CSS。实测菜单缺失，按 Nextcloud 34 的 NavigationManager 注册 navigations/navigation、完整路由及图标，补充提交 e7c8c7a9。第二次原子切换并刷新静态资源缓存标识。没有替换数据库、改变权限或重启 Cloud。门户 1/1，Cloud 4/4，维护模式关闭。
- 正式网关 Chromium 复测两个学生登录、工作区 200、门户仅显示通用网盘入口、点击进入仪表盘、通过应用菜单打开论文归档、新建论文显示正确导师且无长 UID、取消。五个 OIDC 身份的角色、旧版页面、返回门户、DAV 与共享库入口均通过。沿用 R46 接口探针，输出中的 R46 是接口标签。实际版本按部署文件摘要判断。
- 01 发布前回读 02:34 加密日备，切换前端后额外执行 18:04 备份并回读，含数据库头、应用和文件压缩包。18:04 备份早于菜单修复，若从该份恢复需要补应用 nav stage 和 nav switch。NAS 私有临时目录通过接收、重复接收、回执、验证、导出 ZIP 与原字节比对。接收与审计正常，正式库 0 批。学生提交、教师退回、补交和审核通过见[隔离联调](COORDINATOR-R47-REVIEW-02.md)。未在正式库造测试记录，实际首篇回执和独立备份仍待核验。

## 复核

在中央目录执行以下只读检查。

```bash
python3 -IB scripts/operations/control02/paper_r47.py verify
python3 -IB scripts/operations/control02/paper_v2_release.py --verify
python3 -IB scripts/operations/nextcloud-library-verify.py --uploads absent --direct --r46
```

## 回退

保留原 R46 配置卷和 Cloud 同卷 .r47-66aed2d1、.r47-nav 两份目录。门户回退已通过 Kubernetes 服务端 dry-run。未切回旧版中断用户。完整回退前确认没有后续版本、在途提交或未保存表单，先恢复原门户入口，再逆序撤回导航和前端。旧端有跨标签页误送审风险，回退期间避免并行编辑。只回退代码，不恢复旧数据库或用户文件。

```bash
set -e
python3 -IB scripts/operations/control02/paper_r47.py portal-restore
python3 -IB scripts/operations/control02/paper_r47.py nav restore
python3 -IB scripts/operations/control02/paper_r47.py restore
```
