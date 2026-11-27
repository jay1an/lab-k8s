# R26交付审查：界面主体和镜像已接收，W3收口与镜像独立验并行

2026-11-27，新加坡时间。读取W1 9220f1c、W3 d006c9a（66ceab1/15180f7）、W4 96d6996
（dfd5972）。本轮仅评审/源码合流及一项普通用户只读查询，没有发布或网络修改。

## 已接收

- W4退出卡两项对比度14.64/5.62、CPU字段/0秒中央原用例1项、退出及池原8项均过；已看
  signed-out.png/cpu-pool.png，两窄屏文件存在。退出图是fixture仍登录状态，非生产退出成功。
  W4主体合0f762b2，报告087e7e7；还留CPU页脚一句GPU提示，已补整卡负例并定点退回。
- W1镜像确实存在，中央仅读原生OCI index/manifest/config确认amd64、USER1000；manifest
  9dac2333…，大小1745814528B。已给W3实际不可变引用，不将archive SHA/config ID误用为
  Kubernetes镜像摘要。配方/说明合608cfa3，**未声称只读根和ping已通过**。
- W3两个HomeInit脚本测试通过。但不能据此证明已Initialized旧Home在启动路径会自动处理。

## 还需修订

W3：home_task.go仅`!Home.Initialized`才运行HomeInit，缺已READY旧Home普通启动接线。
脚本对任意空不可写目录都改名，未限root属主；日期+PID备份名在不同容器同秒同PID可冲突，
应补有界安全处理/并发测试。模板镜像材料仍写等W1，实际handoff已到。

网络renderer中央3测试有6个失败子情况：两份策略均无同owner UDP ingress（仅egress）；
999.168.1.5、192.168.1.999、前导零IPv4未拒；True被当作整数端口。
`scripts/review/r26-regressions/network_check.py --source <W3树>`可复现，全部离线。
网络仍未apply，server dry-run和流量验证保持待现场，不据规则文字宣称可用。

W4：整张CPU卡仍有“当前有空闲GPU”的通用页脚。新整卡用例失败，提示只改这一句，不重做
已过主题/退出状态或截图。`r26-regressions/run-portal.py`已包含增强用例。

## 镜像独立验证

W1的rootless netns `ping_group_range=1 0`不能代表真实K8s工作区。中央普通成员对当前运行
A的只读查询实际为`0 2147483647`，证据target/review-r26/ping-group-range.json。
因此不要求先改主机sysctl；交原W5用私有namespace模拟实际组范围、真正只读根/drop ALL/
无提权验证UID31011/31012的镜像及loopback ping。不能用给应用加NET_RAW的方式过测试。

## 下一轮顺序

**原W3小修、原W4一句文案、原W5固定镜像QA可同时开始**，各有相邻R26F/R26提示词。
W1/W2无新任务、不新增worker/自动消息。W3可先消费handoff准备新模板，最终联合验收等
这三条齐备；当前不要求用户root导入/改路由或启停工作区。
镜像handoff已写target/review-r26/image-handoff.json；当前中央087e7e7包含W1/W4主体，
W3已知缺口产品尚未合入。线上仍R25；保护两运行工作区、个人盘/文件/预算及旧路由。
`.kube/`及所有未提交W5报告保留，不SHA/历史全矩阵/重做NAS。
