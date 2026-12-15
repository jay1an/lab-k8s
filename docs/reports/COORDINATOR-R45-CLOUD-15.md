# 论文归档接收及回执

2026-12-15。操作者检查 watch 和 verify 定时器均 active，最近一次服务结果 success。watch 摘要前缀 92f425ea56308208，verify 为 0637556b5c34cf6a。静态关键词显示 watch 引用 nextcloud-data/__groupfolders/2/files、按系统日期设置 YEAR、移动文件、修改权限和计算摘要。尚不能判断是否按发表年重设 YEAR，也不能据此证明具体论文已完成归档。现场 lab_papers 和 archive-receive 尚不存在。

现有候选将教师确认的批次按 ID 交付私有目录。先保留隔离，不能让学生直接写入旧共享空间。后续对接重点是发表年与处理年分离、保护原件、避免同名冲突、独立验证最终附件与清单、断点对账。只在核实真实归档结果后，由受控服务写出独立回执，网盘只读。回执格式及 [W2 页面任务](../coordination/workers/r45-cloud-15/W2.md) 已约定。中央 cloud-paper-web.py --receipts 用隔离 Nextcloud 和合成回执复现 Expected matching final receipt。此功能尚未实现。

控制节点执行 sudo /usr/bin/python3 -IB scripts/operations/nextcloud-paper-contract.py。仅从两份摘要匹配的服务脚本取指定行段，过滤常见敏感字段与注释，降权后写到 git 忽略的 target/paper-contract-*/contract.json，目录 0700、文件 0600。片段仍按私有运维材料处理，不粘贴、不提交、不执行。仅测试过合成输入的过滤、权限与版本漂移拒绝。未修改线上配置或归档资料。
