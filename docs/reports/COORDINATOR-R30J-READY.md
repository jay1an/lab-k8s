# R30J 已验收，真实操作包待控制节点终端执行

2026-12-01，新加坡时间。W3 064539f/d1a0c81 修订合流；中央六项安装探针及原三个脚本通过。
R30 功能源码仍冻结 a3e2994，两镜像沿用已验缓存产物，不重建/下载。

## 已完成

- W3 R30H/R30J 六份提交已合流，原路径/权限/失败切换/依赖/开机启用问题通过。
- 统筹新增 prepare_live.py：正常管理员 OIDC + 当前 PVC/PV 导出三名试点的真实当前后端，
  NFS仅r8-admin，Longhorn仅r22a/r22b，过滤已迁用户的旧NFS绑定，真实配置存target私有目录。
- 创建4个专用观测身份对象（SA/只读角色/绑定/SA凭据）；真实权限检查PV读取和Replica列表允许，
  Secret读取、Pod创建拒绝。该身份没有资源写入/exec权限，不用管理员kubeconfig。
- 用该只读身份实际运行冻结observer，两个Longhorn卷位置均读取成功：当前副本在lab-t4-01。
  没有向观测API上报，也没有挂盘或访问用户文件。
- 两服务发布prepare/check及server dry-run通过，实际基线20PVC/0运行workspace Pod。
- 发布入口额外要求同一冻结来源的完整host-installed标记，避免仅镜像导入成功便提前更新；
  缺标记负例在备份/rollout前拒绝，未操作真实数据库。
- 统筹host_step.py将两镜像导入和两个独立后台安装合并为一次终端操作。真实root阶段先只读
  核对既有executor配置、/data文件系统/UUID、root registry绑定及内核100GiB限额；不设置额度。
  三项合成预检验证只用quota state/get、错挂载/项目会拒绝；默认inspect通过且无host写入。
- Wrapper约束公开代码安装的umask，Longhorn独立runtime drop-in将HOME设到私有/tmp作kubectl
  缓存；Root token/registry仍经私有配置/LoadCredential，不递归改旧目录。

## 用户下一步（同一条终端命令）

```bash
sudo python3 /home/jay1an/coder/development/target/prepare-storage-r30/tools/host_step.py \
  --bundle /home/jay1an/coder/development/target/prepare-storage-r30 --execute
```

sudo用于读取内核配额及安装专用后台、导入节点镜像缓存。执行不改个人目录/配额，不启停workspace。
请等命令结束；最终应显示imported=true、count=2、observer_installed=true、kernel_quota_checked=true。
waiting_for_api=true暂时正常：现网仍R29，新API发布后后台按60秒周期自动采样，不需要再sudo启动。
中途的单独imported结果不能代替最终host-installed.json。

## 统筹续接

读取checks/host-installed.json及两unit状态；实际marker成功后运行：

```bash
python3 deploy/coder-candidate/storage-r30/release_two_services.py check \
  --bundle target/prepare-storage-r30 --repo /home/jay1an/coder/development
python3 deploy/coder-candidate/storage-r30/release_two_services.py publish \
  --bundle target/prepare-storage-r30 --repo /home/jay1an/coder/development
```

publish复用已验R25操作器，先生成并核验私有Policy备份，再仅更新Policy/Portal，
新Policy启动应用加法migration0026。之后验收至少两个采样周期、r8-admin无workspace也有真实quota、
A/B真实副本位置、成员/管理员同卷一致、20PVC保持及原样本时间语义。

## 当前限制与证据

当前尚未导入两镜像、安装host后台、运行migration0026或更新两服务；现网仍R29，未知用量尚未解决。
只覆盖三名静态试点；新用户/后端迁移后需更新受信targets，不能宣称自动覆盖所有未来用户。
保留旧NFS/10.0.0.179兼容路由，NAS/Runtime/Coder/模板/helper/用户容量均不动。
所有worker本轮关闭，无新worker、W5轮次、旧矩阵或SHA全审计。

证据target/prepare-storage-r30下：PLAN.json、checks/observer-control-{plan,ready}.json，
evidence/longhorn-location-preflight.json、private/observer-input（私密，忽略，不提交）。
源码/报告按用户要求做Git提交；本轮未推送或修改GitHub main。
