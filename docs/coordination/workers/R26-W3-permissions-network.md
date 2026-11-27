# 原 W3 R26：目录自动处理优先，开发网络方案随后

继续 `/home/jay1an/coder/worktrees/w3-round6-joint` 原分支，安全同步中央最新源码。
只改Runtime/受控模板与准备材料；不SSH/真实账号/Secret/集群写/安装VPN/节点路由/工作区
启停，不新worker。两段可分别提交，**权限小修不等W1**；镜像接线最后等W1新清单。

## A. 让用户不再逐个修目录（优先）

r22b现有Home挂在/home/r22b，UID/GID31012。其dev是遗留root:root0755空目录；r22a此前
同样问题。统筹已经分别以本人身份保留空旧目录、重建0700 dev、写入/fsync/读回/删自有探针
通过，无root或重启。B证据target/review-r26/r22b-dev-repair.json；用户旧shell须cd后再进入。
这只是修当前阻断，产品还要自动处理。

现源码HomeInit workingDir="/"已上线，工作区working_dir=local.home_path、根只读，Home又
兼容挂载/home/dev。请跟踪旧镜像默认/home/dev与init历史，确保新Home不会再制造root dev。
由注册数值身份自动初始化本人dev；遗留空root目录可通过非root受控入口安全处理并保留，
已有正确目录/文件不变，拒绝symlink/错卷/错身份；非空且不可写需明确错误/管理处置，不递归
chown、不chmod777、不root Pod、不由前端传路径。必须覆盖新用户、旧空目录、已有数据、
重复/并发启动、用户名变化不改UID及同用户共享盘；不要声称整个Home根0777已收敛。

## B. 开发网络与VPN接入（先准备，不apply）

当前Calico实际池172.20.0.0/16、VXLAN Always、natOutgoing=true。不要按Node.spec.podCIDR
推导实际Pod块：本次A=172.20.175.107@t4-02，B=172.20.245.29@t4-01，均在运行，不能动。
当前两namespace默认拒绝，仅同owner TCP、DNS、Coder3000、192.168.1.205:443；
无LAN开发访问/公网HTTP(S)/ICMP/UDP直连规则。
实测控制能ping192.168.1.5；两Pod无特权ICMP到该PC/彼此均timeout，GitHub/HF/USTC TCP
也超时。Coder CLI在控制节点实测走DERP，STUN缺失且UDP不可达，不能当成Mac端P2P。

用户要Pod互ping、访问自己的PC、git/HF/工具下载，以及以后向日葵里的蒲公英VPN访问。
准备管理员可配置、范围受控的实现/渲染及联合步骤：
- 先支持两试点owner之间ICMP echo；不同owner业务端口继续隔离。同owner开发TCP/UDP按
  合理规则支持；不得以全PodCIDR全协议放开替代ICMP，不向用户开放其它Home/NFS/API/DB。
- 192.168.1.5开发主机双向ICMP及显式配置端口；公网HTTP/HTTPS/Git可用的出口规则。
  保留DNS、Coder及存储必需路径，排除管理/数据库/私有Home端点；空配置不能放全网。
- Coder UDP/STUN/P2P单列配置/测试，保留DERP后备；不要保证NAT下永远直连。
- 双向访问PodIP需要子网/回程路由与防火墙；natOutgoing可改变发起连接的源IP，需实测。
  VPN进电脑/受管网关，不进每个用户Pod；评估设备组网IP与Pod子网转发是否真支持，给
  Linux网关/旁路方案与待输入，不能把Windows/mac集成功能当作Linux网关已可用。

标准K8s NetworkPolicy无ICMP字段，需核当前Calico规则及与已有默认拒绝的顺序/作用域，
来源仅两试点owner的受管workspace，不影响infra/旧用户，不给Runtime通配集群权限。
交小范围正负例/渲染产物，不在线apply；正式路由/Calico写由统筹与用户验收。

官方依据：coder.com/docs/@v2.38.7/admin/networking、
docs.tigera.io/calico/latest/reference/resources/networkpolicy、
service.oray.com/question/56767.html、service.oray.com/question/15670.html。

W1交新环境后，再备受控模板新版本/目录，但不重指旧环境ID、不改immutable含义或偷偷替换
用户镜像。现版本e283…继续保留，工作区自动升级需统筹明确操作。
报告 `docs/reports/W3-R26.md`，区分代码/隔离测试与待现场项，不旧矩阵/下载/SHA。
