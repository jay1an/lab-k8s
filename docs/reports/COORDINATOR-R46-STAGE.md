# R46 现场准备

2026-12-17，lab-control-01。当前 R45 在线，02 的 cloud-0 为 4/4，Nextcloud 34.0.6 无待升级和维护状态。R46 尚未启用。只读检查发现旧版 4 个文件、旧只读回执挂载，未见 lab_papers_identity 绑定目录。不要用仅支持初装的 paper_release.py 覆盖现有应用。

## 已完成

- paper_verify.py --live 通过 r22a、r22b、r45-teacher、r8-admin 的实际 OIDC 与旧论文页权限。nextcloud-library-verify.py --uploads absent --direct 通过五个账号。3 个学生组账号、2 个教师组账号有非空且不可自改的显示名，未核实真实姓名，未创建师生绑定。现有 admin 组还包括本地应急管理员。
- 01 的旧接收、审计和研究归档备份任务上次结果成功。现有加密日备范围含 nextcloud-data 和 manifests。两者与日备仍在同一 NAS，不能据此宣称独立备份。
- 从 c9e27de6 的 web/lab-portal 和 contracts 构建生产候选。VITE_CLOUD_PAPERS_ENABLED=enabled，使用现有 coder、apps、idp 登录域名。9 项入口测试、类型检查、生产包检查通过。未发布镜像。临时构建位于 target/r46-stage.Av1ICoT1/web/lab-portal/dist，元数据取自当时中央 HEAD ec50c6cc。
- scripts/operations/control02/paper_v2_probe.py 用 02 同镜像、UID 99、独立内存卷执行 PHP 语法、运行依赖、合成论文归档、重复接收、回执、ZIP 和原文比对。临时 Pod 已移除。paper_v2_runtime.py 只从固定目录加载代码，拒绝越界输出和异常 ID。未使用测试导出脚本。paper_v2_plan.py 只做服务器 dry run，PV、PVC、不可变 ConfigMap、StatefulSet 补丁均通过。旧挂载保留，仅 app 增加只读归档和程序挂载。
- paper_v2_stage.py --check 通过 systemd 文件语法检查。sudo -n 无凭据，尚未在正式 NAS 执行 --prepare。

## 01 下一步

由操作员在终端运行 `sudo /usr/bin/python3 -IB scripts/operations/control02/paper_v2_stage.py --prepare`。先验证旧任务及最近 30 小时加密日备，认证并解密 DB 包核对头部，校验应用和文件包摘要、tar 可读性。随后安装 /usr/local/lib/lab-paper-v2，以 UID 99 在 manifests 下随机目录演练并清理。准备私有 lab-papers-v2 和 nextcloud-data/lab_papers_v2/queue，安装未启用的接收、审计单元。不会开启新定时器、替换网盘或重启 Pod。若中断先核对输出，不覆盖内容不同的已有文件。

## 后续切换边界

确认真实 NAS 演练和备份读回成功后，先以隔离 Pod 实测 02 只读挂载、导出和回执，再安排 4/4 Pod 的 OnDelete 变更。保留旧程序和旧配置、当前工作负载版本。配置 v2_root=/archive-store/nextcloud-data/lab_papers_v2，v2_queue_root 为其 queue 子目录，v2_archive_root=/paper-archive-v2，v2_receipt_root 和 v2_failure_root 分别为其 receipts、failures 子目录。v2_bundle_command=/usr/bin/python3 -IB /opt/lab-papers/paper_v2_runtime.py bundle。接收与审计健康后再切开关，核对管理员、测试师生绑定、旧版只读、门户互跳、日备恢复和实际回执。出现异常先停止新版写入，保留所有在途数据，禁止恢复旧库覆盖新增记录。当前不自动绑定真实学生。
