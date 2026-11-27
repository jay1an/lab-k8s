# R26F审查：镜像和界面通过，目录例程仅剩并发/不可读处理

2026-11-27，新加坡时间。已读W3 997ada6（产品6dd82f7）、W4 ce810c0（产品b37f09f）、
原W5未跟踪报告W5-R26-IMAGE。报告原件均保留，不替W5修改其结论。

## 本轮已通过

- W4整张CPU卡负例1/1，退出卡两项对比度14.64/5.62；CPU/GPU和退出既有状态测试上轮8项
  已过。本次小修合b681662，报告cd0809e，不返工颜色/截图。
- W3网络3项回归全部通过：同owner UDP双向、严格IPv4、bool端口拒绝；普通启动入口已接
  ensure-dev，单进程Python脚本和启动顺序检查通过，HomeInit Go目标通过。
- W5实际验证新镜像UID/GID31011/31012、根只读、capabilities全空、noNewPrivileges、Home/tmp
  可写、同UID重建保留、工具/虚拟环境及loopback ping。不给应用额外NET_RAW/NET_ADMIN。

## W5标记的两项blocked如何处理

Buildah缓存的fde8…与归档9dac…是不同镜像表示，W5记录其config/diff_ids相同且本地tag不能
按9dac查询是准确的；但不能据此推断containerd部署引用不成立。
中央以UID1000启动自己独立的containerd2.3.6，自有root/state/socket、CRI关闭，不用宿主
daemon或k8s缓存，对原OCI执行import --local --no-unpack --digests后，确认精确引用
`lab.local/cpu-dev-diag@sha256:9dac23335e7a9af7548a2cb70b8f88d96145dcb372a710a3d20ac0596a764737`
存在且manifest内容可读取。专用进程已terminate/wait，临时库/内容目录回收。
这是实际内容导入与引用验证，**没有展开rootfs或启动应用，也不是节点部署**。
证据target/review-r26/containerd-reference.json，入口r26-regressions/containerd_reference.py。
所以固定引用疑点已关闭，不重建镜像、不降级为tag。

W5私有user/net namespace只映射65536组，不能写入完整0..2147483647，但其0..65535覆盖
实际31011/31012且两者ping都通过；对本次两UID的允许判定等价，因此接受此有限覆盖。
没有声称完整生产范围已复现，不据此要求修改主机；真实节点运行及跨Pod/PC/外网仍待联合。

## W3尚需收口（已复现）

- 共享Home两个Pod可有相同PID，`$dev/.lab-home-init-$$`发生碰撞。中央仅替换脚本PID
  token模拟同PID，实际跑两个普通用户并行文件系统操作，结果exit1/exit0，文件未变。
  入口parallel_dev.py，结果target/review-r26/parallel-dev.json；不冒充真实Pod/PIDns实验。
- 不可读、非空目录枚举失败，`find`错误被`[ -z ... ]`吞掉，脚本仍exit0并挪走原目录。
  中央模拟root stat但使用真实无读权限目录（与worker模拟方法一致），原inode改变、出现
  1份backup。数据在backup但路径被错误替换，不符合无法确认空目录就拒绝的要求。
  入口unreadable_dev.py，结果unreadable-dev.json。
- 遗留root目录的检查到mv也需并发保护，避免后一个初始化搬走刚变成可写的新dev。
  这项是源码审查要求，不写成已运行的失败用例。

只给原W3 R26G短提示词，W1/W2/W4/W5暂无新任务。W3产品未合入，中央已有W1/W4。
修后再合流准备联合更新，无需重跑已通过镜像/界面/网络验收。
现网仍R25，未新增节点导入、服务/模板更新、网络/路由/VPN写或用户工作区启停；
保个人盘/文件/预算、.kube、未跟踪W5报告和旧路由。
