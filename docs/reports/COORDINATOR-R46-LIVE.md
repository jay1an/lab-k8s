# R46 论文归档与门户上线

2026-12-17 新加坡时间。lab-control-02 已启用 R46，01 的接收和审计任务已启用。门户 https://coder.lab.apple1ab.site/lab/ ，论文 https://cloud.lab.apple1ab.site/apps/lab_papers/ 。本次没有在正式库批准测试论文。

## 现场记录

- 操作员从日备 20261217T023349097602 在内存中恢复应用、570 个普通文件和 PG16。五项计数一致，r22b 登录、DAV、R46 页面、旧版和返回门户通过。临时 Pod 删除。01 新版接收和审计均成功，日备计时器活动。
- 正式网盘挂载采用 OnDelete。首次容器就绪时网关短暂返回 502，触发旧模板回退。回退后网关恢复 200。增加有限重试后再次切换成功，四个账号通过旧版回归，数据库和数据卷未替换。已核对 02 的只读挂载和程序摘要。
- lab_papers 以 c9e27de6 的审核文件原子替换，portal_link 已启用。r8-admin 加入独立组 lab-papers-admins。最终五账号 OIDC、权限、旧版查看、门户跳转、资料库读权限与上传入口通过。r22a、r22b 按用户要求各临时绑定 r45-teacher，绑定无自动到期。专用验收账号 r44qaabf396 最初绑定验证后已撤销，最终 0 位导师。操作留有审计记录。
- 门户保留原镜像和登录配置，使用不可变 ConfigMap portal-r46-319022a024c5 只读挂载正式静态资源，不包含源码映射。滚动更新后门户 1/1，网盘 4/4。网关实际返回的 HTML、JS、CSS 摘要均匹配。下次更换门户镜像时需同步去掉或更新该卷及挂载，避免覆盖新镜像资源。
- Chromium 直连 206 通过实验室账号登录，侧栏和总览均有论文入口，点击进入我的论文。首次使用向导遮挡按钮，已通过 Nextcloud 当前版本欢迎提示接口为 r22a、r22b、r45-teacher、r8-admin 关闭本次提示，未修改全局设置。两个学生新建表单均可选导师，管理页面可见师生管理和改派。没有保存测试稿。生产尚未验证首篇真实论文从送审到归档的完整回执，独立备份未验证，切换后首份日备尚待运行。

## 复查与回退

在中央工作树使用普通操作员身份复查。

```bash
python3 -IB scripts/operations/control02/paper_v2_release.py --verify
python3 -IB scripts/operations/control02/paper_v2_portal.py --verify
python3 -IB scripts/operations/nextcloud-library-verify.py --uploads absent --direct --r46
```

切换脚本只适用于记录的旧版基线，禁止重复 apply。若需回退，先停新版入口并核对在途提交及回执，保留新版私有目录和全部新增数据。可关闭 lab_papers 的 v2_enabled 恢复旧界面，旧程序保存在 custom_apps/.r46-switch-c9e27de6/papers。仅在核对模板没有后续变化且不再依赖新版挂载时，才使用 01 私有 target/r46-rollback.o44j0ouq/mount-reverse.json 恢复原模板并安排 Pod 重建。门户前版为 lab-portal-candidate-6686759978。不要用旧数据库覆盖新增记录。
