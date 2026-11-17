# R14联合窗口：先Home，再CPU工作区

当前为准备计划，不是已执行记录。用户要在control-01的/data暂代NAS，并验证实际额度修改与工作区/权限；具体产物由四worker完成后，统筹组装可审阅包。root只在用户终端联合执行，不由worker操作。

## A：运行起真实Home链

1. 备份候选Policy库及本次相关配置/注册表（若已存在）；读当前两用户预算，保留旧PV/PVC、目录、A0/A1和所有用户文件。
2. 用本轮源码构建必要Policy/Runtime产物；复用已缓存底座及工作区镜像，不重新下载Code/provider或全包对账。导入新的服务镜像由联合主机步骤完成。
3. 部署owner受限的Runtime基础服务与相关私有token/TLS。由真实Runtime创建两Namespace、投影非固定Home容量并报告NamespaceReady；Home还没创建时不能循环等HomeReady。
4. 部署容量任务内部兼容扩展与迁移；已有待领取任务保留。新root安装器将存储执行器、回环内部连接和runner安装到独立路径，只管理/data/lab-storage-platform及自己NFS片段，保留原NFS服务/导出。
5. 页面按当前预算申请Home，观察claim→实际目录/硬配额/NFS→Bound Retain卷→报告→页面READY。所有数值以后台最新预算/实际读回为准。
6. 保存新容量：停止使用中的工作区后可扩容/缩容；小于已用量明确失败；验证文件/UID/GID/project/逻辑claim保持，失败可恢复。硬配额越限用小容量受控测试，避免为验证在控制节点制造百GiB实际写入。

## B：真实CPU生命周期与权限

1. 同一真实Runtime TLS用于限定两owner的准入，必要公开CA ConfigMap就绪；不出现暂时全群Fail的webhook。
2. 精确读取Home绑定，显式free-gate发布CPU 2核/4GiB/0GPU模板，实际template/version登记到Policy；免费版组织可见性在包中明确说明，不依赖付费ACL。
3. 用成员真实浏览器/API创建，联合核对Coder build、Pod/Quota、Policy预留/实际占用；普通成员修改预算/越权管理必须被后端拒绝。
4. 停止并等实际工作负载消失/Policy observation确认后释放计算；重建读取同一Home标记文件。删除工作区仍保留Home与quota。
5. 超CPU/并发数、错owner/版本、无Home、未批GPU等必须拒绝且没有额外Pod/额度占用。必要额外测试身份或临时预算变更在具体包内单列、结束按原预算恢复。
6. 基础链通过再验原生终端，应用域名/TLS/DNS就绪后验VS Code/Jupyter；随后再做批准单卡GPU，不把还没运行的项目写通过。

## 回退与边界

优先冻结本次模板创建，保持观察器到工作负载清理/计算释放确认。仅停/撤本次控制器/存储unit/自己NFS片段及新入口；保留Home、注册表、数据库、Retain卷。容量维护可能涉及本账号存储对象受控重绑，不得用批量删Namespace/PV/PVC作为回滚，不删用户文件，不停止共享NFS服务。

当前未解：四方R14代码/共同任务扩展、Runtime owner与存储投影、实际镜像及私有输入、具体对象清单/主机命令。这里只描述联合顺序；执行前补齐实际包和检查结果，再交用户终端单一root入口，不索要密码。
