# R262 师生送审与个人文件传输

2026 年 12 月 30 日，UTC+8。[R261 试用评估](COORDINATOR-R261-ASSESSMENT.md)发现的中断、交接、补交、复审、分类和个人文件入口问题已在 [Nextcloud](https://cloud.lab.apple1ab.site/apps/user_oidc/login/1?redirectUrl=%2Fapps%2Flab_papers%2F) 与[门户](https://coder.lab.apple1ab.site/lab/storage)更新。应用源码 `8358e332`，发布工具和回退验收 `5e8752d5`。后端、数据库、工作区、NAS 和归档接收器沿用 [R260](COORDINATOR-R260-REVIEW.md)。

## 师生操作

| 场景 | 结果 |
| --- | --- |
| [断网与结果不明](../../deploy/coder-candidate/r45/thesis/lab_papers/js/r46/decisions.js) | 处理时锁定按钮。回复中断先用原操作编号读取结果，无法连接可点“重新核对”。确认未改变且仍有权限时才能手动再提交。意见留在当前窗口，修订冲突时可复制。关闭或重载不承诺恢复文字，换登录人后清空 |
| [等待对方操作](../../deploy/coder-candidate/r45/thesis/lab_papers/js/r46/activity.js) | 切回页面或网络恢复时核对。可见的导师队列及等待处理的学生列表每 20 秒检查一次。输入中保留当前内容和原修订，避免旧审核决定套到新稿 |
| [退回后处理](../../deploy/coder-candidate/r45/thesis/lab_papers/js/r46/feedback.js) | 学生可直接“编辑基本信息”或“补交材料”。“保存修改”仍需补交。确认“结束本次送审”才回草稿，文件、意见和操作记录都保留。有未完成上传时禁止结束 |
| [再次提交](../../deploy/coder-candidate/r45/thesis/lab_papers/lib/Workflow/ReviewChanges.php) | 导师先看上次意见、改过的字段和涉及的材料类别，再做决定。对照依据是最近一次退回时的字段与文件摘要。旧记录没有对应摘要时提示人工核对 |
| [材料分类](../../deploy/coder-candidate/r45/thesis/lab_papers/js/r46/classification.js) | 在正文位置一起选择 PDF、CSV 和 Python 文件，上传前可调整建议或批量指定。上传后直接改分类，不用重传。指定的子目录、文件夹和续传保持原路径 |
| [个人文件](../../web/lab-portal/src/components/WorkspaceTransfer.tsx) | 个人盘就绪但未开通两种同步目录时，个人磁盘和使用指南直接指向能用的 JupyterLab 或 VS Code。没有可用连接时可去工作区，符合条件的首次使用者可建 CPU 工作区。页面不会代为开机或分配 GPU |

首轮可以按[学生指南](../STUDENT.md#论文送审)在确认页选“保存并退出”。示例标题没有特殊权限，通过审核就会进入正式归档。已通过和已归档版本仍只读。

## 隔离验收

- 在 `8358e332` 的干净检出执行 `python3 -IBu scripts/review/check.py --committed --only paper-roles cloud portal --browser --nextcloud`。门户 682 项、类型检查、论文接口和浏览器场景通过。使用[浏览器用例](../../scripts/review/local/browser/transfer.cjs)模拟无同步目录、已授权、停机、无工作区、链接不可用和两种可用编辑器。没有代学生创建或启动工作区。
- [师生浏览器](../../deploy/coder-candidate/r45/thesis/lab_papers/tests/r46_ui/handoff.cjs)使用临时 Nextcloud 34.0.6 和独立会话。模拟请求未送达、写入成功但回复丢失、核对请求也离线、学生在导师输入中撤回和切换登录人。核对只读，不重复写入。学生看到原意见，导师在 1280 × 720 首屏看见补写的备注。另用试用包的原始 PDF、CSV、Python 文件走一遍保存并退出，重开草稿并逐字节核对三份下载，导师没有收到待办。
- [毕业检查](../../scripts/review/local/paper_graduation.py)区分保存和结束，验证越权、过期修订、未完成上传和回执。退回后审核人凭本次操作编号只得到本人操作结果，拿不到草稿。模拟审批、回执、失败重试和历史版本导出使用合成论文，未办理任何人的毕业。
- [跨版本演练](../../scripts/review/cloud_transition.py)覆盖旧表单、保留浏览器缓存的升级与回退、上传中途切换、旧版修改后复审、旧版退回后不再使用更早的对照、结束送审后回退。当前和历史 ZIP 与原件比对通过。
- 在 `5e8752d5` 的干净检出复核 `--only ops paper-roles --browser` 与 `--only http --browser`，473 项运维测试、73 项学生服务测试、师生浏览器和跨服务联调通过。另有令牌续期 6 项、个人文件 22 项、成员 4 项。

## 发布与回退

- [网盘](../../scripts/operations/cloud_release.py)只交换 `lab_papers`。相邻版本 48 个运行文件，新版 53 个，审核清单中 22 个变动。切换前检查未交接的决定、活动连接和访问日志。切换后在同一实例复查四个扩展、归档权限、回执、ZIP 工作程序和网盘证书。用验收账号登录，学生与导师的精简列表均返回 HTTP 200，身份匹配。学生空白表单在 320、360、390、420、421 和 1360 像素宽度无水平溢出。
- [门户](../../scripts/operations/r71/portal.py)按固定提交离线构建。入口指向 `portal-r262-dd916a7920d1`，保留前一版和旧页面引用的文件。上线后核对入口和 298 份带摘要的静态资源。用独立验收学生与管理员复查 20 个门户场景，390 和 1360 像素共 40 次检查均无横向溢出。
- 上线后 `labctl.py access` 12 项和 `labctl.py doctor` 72 项均通过，四个网盘扩展与预期一致。再次执行门户 `verify`、`check-rollback` 和网盘 `verify` 全部通过。回退只做预检，未切回旧版。
- 仅门户异常时，先用 `r71/portal.py check-rollback`，再用 `rollback` 恢复 `portal-r259-42e1ba319f3f`。仅论文应用异常时，先保留窗口内的意见，确认无待交接审批，再用 `cloud_release.py restore` 恢复相邻版本，重新打开页面核对。两项均使用[运维目录](../../scripts/operations/README.md#网盘扩展的版本顺序)下的脚本，分别处理程序文件。保持网盘数据、已审批结果和工作区不变。

现网页面使用独立验收身份做只读核对。送审、退回、审批及断网演练只在隔离实例完成。主机浏览器使用模拟视口，未覆盖校外网络、实体手机或师生自行试用的反馈。

## 发布记录

| 组件 | 来源和验收标识 |
| --- | --- |
| 后端组合 | `r259` |
| Policy | `e5db5ce602c0`，二进制 `54c7f746630e` |
| Runtime | `e5db5ce602c0`，二进制 `89ede5b92ab8` |
| 门户 | `8358e332a99a`，`portal-r262-dd916a7920d1` |
| 账号后台 | `30566b30b9de`，清单摘要 `8431333007bd` |
| 网盘扩展 | `lab_exchange_dav` `a4c2235a647b`、`lab_papers` `8358e332a99a`、`portal_link` `2041ef77eb61` |
| 01 论文接收与 02 批量导出 | `archive.py` `bee18703886b`，回退版 `537be6b34807` |
| 实验盘文件服务 | `94216205f9b5`，二进制 `0514f62e2a67` |
| 独立项目文件服务 | `d03b6bb0917d`，二进制 `15d8fd23d8d8` |
| 显卡遥测 | 采集 `84c521e118ef`，二进制 `662c44047b12`，读取 `8b15a64a5bda`，二进制 `33cec9d2b533` |
| 镜像目录 | `workspace-images-225acd3b3aed` |
| 工作区模板 `lab-cpu-small` | `0f93e79f-b9d1-455a-9f6e-aa674db73886` |
| 工作区模板 `lab-gpu-t4` | `74e6c352-b3ba-4f45-8ea1-78ad86f27073` |
