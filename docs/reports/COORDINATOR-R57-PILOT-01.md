# R57 单账号试点准备 · Linux 镜像兼容性

用户回传 node_check.py 两台 T4 通过。匿名样本可冷导入，manifest、CRI 配置 ID 和完整引用匹配，测试引用已清理。此步骤没有启动工作负载。已离线编译 Policy、helper 和作业进程，未部署。个人镜像入口仍关闭。

## 真实样本

中央 target/prepare-development-r26/compute-r26/images/cpu-dev-diag.oci.tar 的 manifest 与 R55 官方 CPU 目录一致（9dac23335e7a9af7548a2cb70b8f88d96145dcb372a710a3d20ac0596a764737）。只读遍历得到 20 层，187315 个成员，普通文件合计 4836909990 字节，898 个符号链接（115 个含上级路径分量）、4 个硬链接。第一处相对父路径是 etc/os-release 指向 ../usr/lib/os-release，仍在镜像根内。bin 指向 usr/bin，usr/bin/sh 指向 dash。现网官方模板绕过个人上传流程，不受影响。

W3 在当前限制和放宽资源预算的独立验收中均先拒绝该相对链接。静态代码还要求名为 bin/sh 的直接条目。现有默认解包上限 4 GiB 也小于实际总量。正例测试按 2 GiB 上传、8 GiB 展开、4 GiB 单层、30 万成员预算，仅用于离线检查，部署容量及临时文件预算另核。W1 在核对 diff ID 时拒绝全部软硬链接。原始官方归档缺少 W1 要求的 index 平台标记，正常流程应先经 W3 标准化，再交 W1。

## 独立复测

在各自工作树根执行中央脚本，优先导入当前目录中的相应模块。只读镜像文件，不运行容器。两工可并行。

    C=/home/jay1an/coder/development
    python3 -IB "$C/scripts/review/r57/linux_layers.py" --part runtime
    python3 -IB "$C/scripts/review/r57/linux_layers.py" --part ingest --official
    python3 -IB "$C/scripts/review/r57/linux_layers.py" --part joint --official

W3 拒绝 relative、merged、official，W1 拒绝 simple、hard、relative、merged。联合小样本仅 plain 和 escape 符合预期。escape 必须继续拒绝。联合真实样本待两工修复后由中央复跑。不要为单一官方镜像增加摘要例外。保留多层覆盖和白化语义、摘要校验、非 root 检查和有界资源。修复前不让学生上传后卡在审核。
