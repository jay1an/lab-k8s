# R47 论文提交体验审查

2026-12-18。中央 a8e3485c，现场仍是 R46。[W4 工作单](../coordination/workers/r47-papers/W4.md)。下图是静态设计稿，使用示例姓名和数据。两种配色随 Nextcloud 主题，操作过程中不会自动换色。

[基本信息](evidence/r47-papers/basic.png) · [上传材料](evidence/r47-papers/upload.png) · [确认送审](evidence/r47-papers/confirm.png)

## 复现与判断

用户的深色截图中标签与输入框行内串联，关闭按钮落到左下角，导师旁拼接完整内部标识。保留截图于原会话。R46 的 js/r46/workspace.js 中 openDialog 将 dialog 追加到 body，css/r46/workspace.css 中表单和弹窗却受 #lab-papers-r46 后代选择器限定。即使加载了样式，这些规则也匹配不到。openCreate 另有 login 回退到 uid 的拼接。旧验收能操作到按钮，漏掉了布局和姓名的可读性。

当前在 Cloud 进入论文归档，新建并保存草稿，打开草稿的论文材料，选择类别，再添加文件、目录或从网盘选取。导师通过后按版本归档。门户仍有论文直达和使用提示，单关开关会留下错误的未接入提示。

## 归档证据与边界

在临时目录使用 deploy/platform/nextcloud/paper_archive/tests/test_archive.py 的 made 构造同版八个样本，文件内容为路径编码加 0 到 255 的字节。执行 process_queue、verify_archive、export_versions，导出路径及文件字节逐个一致。样本覆盖论文 PDF、实验一子目录 CSV、处理后 NPY、src/train.py、PT 模型、图表 PNG、DOCX 录用通知和 ZIP 附件。测试后清理。文件扩展名仅为样例，未解析内容，也未验证海量目录或正式浏览器到 NAS 的整条链路。此前整链测试的自动审批因可能触及生产归档而未通过。

lib/Controller/V2Controller.php 送审要求 01 论文材料。缺少 02 原始数据或 04 实验代码时分别说明，03 处理后数据不能代替 02。沿用权限、路径长度、保留文件名和冲突限制。归档不会自动公开到 datasets 或 models。

## 合流条件

以真实操作检查深浅色、窄屏、无障碍焦点、草稿恢复、材料完整性和退回补交。复核门户生产构建只有网盘通用入口。原 R46 发布程序绑定旧制品，重新核对差异与回退方案后再由统筹发布。无线上改动。
