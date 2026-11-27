# R26：开发镜像、目录权限与受控网络

2026-11-27。两条用户反馈一起处理；已完成只读盘点和r22b本人权限续接，没有改现网网络。

## 当前事实

- 活动模板仍68050cc3/e283…，只有一个批准环境cpu-vscode-web-v4-145-2；实际镜像Debian13，
  Python3/Git/curl/apt/code-server4.145.2，缺ip/ping/sudo及PATH里的Jupyter/三Agent等。
  另有cpu-dev/cuda-dev/Jupyter缓存候选，缓存存在不代表已上架。
- 用户已自行新建并运行A=magenta-thrush-80（0afadefb-c4d5-4de1-92c0-d13f6adfdd33）和
  B=ivory-minnow-13（f3377b60-5df7-43f2-a5a4-0ae22a969654）。保留原运行Pod，**不要按旧报告
  说全部stopped，也不要再执行旧a2首采集启动计划**。两Home现已返回真实Agent fresh样本；
  当前采样used=0是Agent返回值，本轮不把它扩张为完整文件系统计量验证。
- A Pod172.20.175.107/t4-02，B172.20.245.29/t4-01。Calico池172.20.0.0/16，NAT出站/VXLAN；
  Node.spec的172.20.1/2.0/24不等于Calico实际分配块。PodIP会随重建变化，不作为永久身份。
- 控制节点→192.168.1.5实测2次ping通过，约3.1ms。Pod→PC/另一个owner Pod的无特权ICMP
  均timeout；GitHub/HF/USTC TCP也timeout，当前策略无对应出口。DNS返回地址不等于可用，
  放行后仍需验证DNS可信性及国内路径，不能保证HF直连。
- `coder ping`从控制节点到A实测DERP中继约1ms，提示无STUN/UDP不通；没有测Mac连接。
  Coder的应用隧道/直连不会自动给电脑到PodCIDR装路由，也不能由ping成功判断P2P。
- A/B容器readOnlyRootFilesystem=true、nonroot、drop ALL、无提权。apt存在但普通用户不能
  安装系统包；系统依赖应进入镜像。可写个人盘里的环境/文件持久，tmp/容器系统层不持久。

## 已修当前B阻断

实测B UID/GID31012，/home/r22b可写，dev为空root:root0755；统筹以B自己的官方SSH会话，
保留原空目录为`.dev-before-r26-…`，建本人0700 dev，自有探针写入/fsync/读回/删除通过，
没有root、递归改权、重启、覆盖用户1文件。**原终端需cd ~后重新cd dev，避免仍停留旧inode。**
这不等于全体用户初始化已修，产品自动处理交W3。

## 发送顺序

原 **W1、W3、W4可同时发**相邻R26提示词，不新增worker：

| worker | 先做 | 依赖 |
| --- | --- | --- |
| W1 | 缓存库存/CPU完整诊断环境/无特权工具smoke | 不等其它人 |
| W3 | 自动目录处理先交小ref，再准备受控网络/ICMP/外网/VPN方案 | 权限/网络不等W1，最终镜像接线等W1清单 |
| W4 | 退出页主题、CPU池字段与时长显示 | 独立，不等W1/W3 |
| W5 | 三方合流后的本轮定向验收 | 等统筹给同一ref；现在不先跑 |

W2本轮无新任务。统筹只评审/合流/安全现场操作，不代写产品、不自动发消息。
网络规则/路由/VPN实际部署另在具体产物验收后联合执行，**本轮没有把全网放开**。

## 网络方案边界

用户要互ping和开发访问；可为试点workspace单独放行ICMP，跨用户业务/个人盘仍按权限隔离。
VPN需要设备组网与子网转发/双向路由/防火墙四者齐备，先选受管网关，不给每个Pod装VPN。
向日葵官方2026-11-23说明Windows/mac16.6+集成蒲公英组网；Linux网关能力仍需单独核验。
P2P不成功时官方仍可中继，因此ping通不证明物理直连。入口域名/CA继续用于Coder访问。

官方资料（已浏览）：
- https://coder.com/docs/@v2.38.7/admin/networking
- https://coder.com/docs/admin/networking/troubleshooting/
- https://service.oray.com/question/56767.html
- https://service.oray.com/question/15670.html
- https://docs.tigera.io/calico/latest/reference/resources/networkpolicy

证据位于 `target/review-r26/`：kubernetes-readonly、workspace-network-policies、calico-ippools、
template-and-workspaces、owner-probes、coder-ping、outbound-readonly、workspace-security、
r22b-dev-repair、home-r22a/b。凭据只在内存/私有CLI配置，不写报告或Git。
保留`.kube/`、未提交W5文件、运行Pod、个人盘、预算、旧兼容路由，不重做SHA/旧矩阵。
