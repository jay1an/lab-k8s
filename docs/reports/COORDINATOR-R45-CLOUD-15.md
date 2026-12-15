# 论文归档接收及回执

2026-12-15。操作者检查 watch 和 verify 定时器均 active，最近一次服务结果 success。watch 摘要前缀 92f425ea56308208，verify 为 0637556b5c34cf6a。静态关键词显示 watch 引用 nextcloud-data/__groupfolders/2/files、按系统日期设置 YEAR、移动文件、修改权限和计算摘要。尚不能判断是否按发表年重设 YEAR，也不能据此证明具体论文已完成归档。现场 lab_papers 和 archive-receive 尚不存在。

现有候选将教师确认的批次按 ID 交付私有目录。先保留隔离，不能让学生直接写入旧共享空间。后续对接重点是发表年与处理年分离、保护原件、避免同名冲突、独立验证最终附件与清单、断点对账。只在核实真实归档结果后，由受控服务写出独立回执，网盘只读。回执格式及 [W2 页面任务](../coordination/workers/r45-cloud-15/W2.md) 已约定。中央 cloud-paper-web.py --receipts 用隔离 Nextcloud 和合成回执复现 Expected matching final receipt。此功能尚未实现。

控制节点执行 sudo /usr/bin/python3 -IB scripts/operations/nextcloud-paper-contract.py。仅从两份摘要匹配的服务脚本取指定行段，过滤常见敏感字段与注释，降权后写到 git 忽略的 target/paper-contract-*/contract.json，目录 0700、文件 0600。片段仍按私有运维材料处理，不粘贴、不提交、不执行。仅测试过合成输入的过滤、权限与版本漂移拒绝。未修改线上配置或归档资料。

## 迁移后复核与接收适配

02 切换完成。01 上的 archive-watch 仅三处执行前缀迁到 cloud-0，已与旧脚本经转换后的全量内容比对，更新 nextcloud-paper-contract.py 的固定摘要。核对结果表明，旧任务按优先级读取论文信息.txt、论文信息.md、metadata.txt 中的年份字段，只接受 20xx，缺失或不合法会退到处理年。只交付 MANIFEST.json 会错分旧论文。旧任务另要求标题，并在归档后生成清单、元数据和归档事件。旧共享区权限不变。

W2 的 9cde0c70 和 04fe63b2 合入中央。重跑隔离 HTTP、撤权、重复确认、七种异常恢复与原审批人保留、Chromium 回执状态均通过。中央适配脚本 scripts/operations/nextcloud-paper-bridge.py 仅提供私有暂存转换和独立核验，未接入生产。核实持久确认记录、接收批次、原件和附件摘要，生成含标题及发表年等字段的文本，附件固定命名并保留原文件名映射。年份在旧任务范围外时拒绝自动转入，不能静默替换为当年。

中央 scripts/review/r45/cloud-paper-web.py --receipts 使用隔离 Nextcloud 真实提交与教师确认、合成归档输出和事件验证。2024、2025 同名论文只交付选中项。错年份、删除事件、同大小附件变更与不完整清单均拒绝回执。有效回执仅在已授权且已确认的页面展示，撤权、回执消失及不重复入队通过。

尚需将私有暂存与实际归档任务安全连接。不能直接把学生材料放到旧共享目录。须先处理旧归档访问范围、独立只读回执目录、日志最新事件选择、幂等交付和异常重试，并明确 2000 年前材料的存储兼容。现场没有接收真实论文，没有开通新论文页面。
