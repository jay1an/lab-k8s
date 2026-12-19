# R50 双节点隔离验收

2026-12-19，中央 8d16933f，试验 ex50-77bd7dd752。结论为子目录方案通过，原候选挂卷根会失败，暂缓学生上线。

在 lab-longhorn-nas-test 隔离命名空间为两个合成账号创建各 10 GiB 的独立 RWX 卷。每卷均观测到 lab-t4-01 与 lab-t4-02 各一个运行中副本，卷 healthy。专用临时类仅为清理测试卷使用 Delete，正式仍须 Retain。

原样以 UID 31011 将卷根挂在 /data 时，WebDAV 启动清理报 open /data/lost+found: permission denied。卷根 0:0 0777，lost+found 0700。分别以 31011、31012 在各自卷内创建 files 0700，工作区 /exchange 与 DAV /data 同时指定 subPath=files 后，两端健康检查通过。无需修改 NAS 或系统目录权限。

- 临时 Nextcloud 通过回环端口转发访问两台 HTTPS DAV。两个账号写入相同文件名、内容不同，各自读回一致。Nextcloud PUT 的文件从另一节点逐字节核对通过。
- 删除两个模拟工作区子 Pod 后，网盘分别首次读取停止前写入的 last.bin 成功。基础检查 Pod 仍挂卷休眠。撤销首个 DAV 凭据后健康检查 503，原路径不再返回 200，另一个账号读取仍成功。随后撤销第二个并移除挂载。
- 写入端退出后，分别用独立临时密钥在 NAS 加密备份合成文件。两次演练每次 4 个文件共 4,194,366 字节。恢复到新目录，从对端节点逐文件核对 SHA-256 通过。测试未执行整卷灾难恢复或启用新日备。
- 临时 Pod、PVC、PV、Longhorn 卷与存储类均已释放。原测试区两个旧 PVC 保留。两个正式工作区保持 Running，4 个 home 通过 home_daily.py --fresh。

## 复测边界

统筹专用脚本位于 scripts/operations。先在 deploy/coder-candidate/r50/cloud 用 CGO_ENABLED=0 go build -trimpath -o 指定临时绝对路径构建 ./cmd/exchange-dav。用 python3 -IBu 运行 exchange_trial.py，传入全新临时目录中的 run.json 路径。等待文件出现后另开终端运行 exchange_trial_web.py，传入同一 JSON 路径和二进制路径，然后运行 exchange_trial_restore.py，传入同一 JSON 路径。完成后在同目录创建 run.done，等首进程退出并核对清理。每次使用新卷，自动等待上限 1100 秒。此流程会创建集群资源并写入临时 NAS 密文，仅限授权隔离验收。

使用测试镜像、exec 注入候选二进制与临时证书、临时 Nextcloud 本地账号。没有验证生产镜像、真实 Coder 生命周期、Keycloak、生产网盘网络策略或已挂载工作区撤权。没有改动正式账号、NAS 配置和生产挂载。

## 下一轮

[W1](../coordination/workers/r50-exchange-03/W1.md) 初始化及备份，[W3](../coordination/workers/r50-exchange-03/W3.md) 模板与准入，[W4](../coordination/workers/r50-exchange-03/W4.md) DAV 清单与启动验证。W2 契约保持不变。统筹合流前复验整套清单、初始化授权及 PVC/PV 准入，后续再验证容量、故障恢复、真实网络、撤权清退及独立日备。
