# R34L：管理员100GiB个人盘已迁入Longhorn并完成NAS备份

2026-12-02，新加坡时间。用户本窗口root检查source_empty=true已核实，与ARMED nonce/迁移创建时间一致；源10000:10000/0700、空目录。

## 实际结果

- r8-admin UUID/管理员角色/UID/GID10000/100GiB保持。正常CLI switch→真实Runtime init→Policy READY，initialized=true；未SQL置READY。
- 初始化以非root10000:10000在lab-t4-02运行，真实Home/dev写入与数字属主探针成功。唯一副本实际在lab-t4-01/data/longhorn，证明此次跨节点挂载/写入路径。
- canonical PVC已受控替换为Longhorn RWX/Retain，未增加Quota或过渡PVC。原旧NFS PV/源目录保留；24个claim中只有本管理员的claim改变，其他23个UID/spec不变。
- 正常管理员会话请求整卷快照备份，NAS backup Completed/100%，目标192.168.1.201:/nas/longhorn-backup，完成2026-12-02T12:45:35Z（20:45:35 SGT），门户last_success_at对应真实完成。
- 管理员正常OIDC登录/管理保持，Runtime恢复replicas=1，未更新其镜像/Pod配置；r22a/r22b个人盘未动。

## 现场修正

Longhorn1.13 admission自动修正长卷名：[官方实现](https://raw.githubusercontent.com/longhorn/longhorn-manager/v1.13.0/webhook/resources/volume/mutator.go)。首次原45字符后端被改为40字符，旧CSI handle错误导致Pending/NotFound；没有任何初始化容器运行。
实际源码确认Home.volume是PV名，备份/位置观测另由PV.csi.volumeHandle解析底层卷，允许两名不同。保留实际新空卷，仅在Runtime维护窗口删除未启动init Pod、重建新PV/PVC的正确handle；旧NFS完全不变。
没有abort/rebegin或改写源检查receipt/Policy READY。待租约自然重领后，Runtime正常挂载、初始化与READY，备份也由同一真实handle完成。
配置已回填；switch_empty_admin.py新增<=40和admitted-name检查，在删除旧claim前拒绝服务端改名；repair_admin_handle.py仅限PROVISIONING/initialized=false/实际空卷/未运行init Pod。
实际server dry-run正反例：52字符被修正到40、23字符原样，均未创建对象。无需重跑已过旧矩阵/全SHA。

## 仍需收尾

已通过个人盘迁移，不等于旧NAS退役完成。旧r8-member仍有一个Coder显示running、K8s无Pod但Deployment replicas1的cpu-agent-r15n（3aaf7f16…），一个COMMITTED预留；必须官方停止/删除及真实观测释放后才能删账号/卷。
旧7个NFS试验、2个default Longhorn试验、旧237KiB备份/兼容地址仍保留。
管理员位置已用现有真实observer producer一次性采集并正常上报，持续observer的受保护registry须将其从NFS映射移到Longhorn；这与旧备份归档/兼容退役一起交原W1准备host包。
后续原W1/W2准备可并行，W5等两者完成再短验；执行仍由用户/统筹，不让worker写现网。此阶段达到重大进展，准备保存当前工作分支到GitHub，main不变。

## GitHub保存

已实际push并ls-remote核对integration/review-round6-closeout=50ee0dd0d94d6be280f6fc69f04282159c57a871，main仍b5d76d170bf25b2e662d1a655b5cacbbfa9863ea。
本轮源码、部署输入、脱敏完成证据和下轮提示词已保存远端；target/、真实凭据/数据库备份/镜像未提交。此结果续记仅本地小提交，不再次push。
