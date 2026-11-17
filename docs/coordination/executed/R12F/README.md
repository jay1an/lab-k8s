# R12F 实际页面更新与待部署采集

本目录区分已执行与待执行配置；不重放 A0/A1 账号或数据库初始化。

## 已执行：候选 Portal

- `lab-portal-candidate/lab-portal-static-r12f` 提供本次 HTML/JS/CSS 三个文件，约 329KB；实际 ConfigMap 在中央 `target/review-r12f/portal-static.yaml`，不将编译后的 JS 复制进 Git。
- `portal-deployment.patch.json` 是实际 Deployment 覆盖层。原 Nginx 镜像不变，新增只读 projected volume，将三个静态文件和 `lab-portal-identity/identity-config.json` 挂到站点目录；原 cache/tmp/run 卷保留。
- `portal-identity.json` 已写入现有身份 ConfigMap，正确版本与固定 issuer/client/退出地址生效。
- `coder-support-links.json` 已写入 `lab-coder-official/coder-env` 并重启 Coder，但社区版实际页面未显示，仍待前端导航补丁，不能将它计为已完成功能。
- 更新后真实 HTTPS 浏览器 10 项及六服务 Ready 已验。入口仍为 `https://coder-candidate.lab.internal/lab/`。

## 回退本次页面覆盖

实际更新前备份在中央 `target/review-r12f/{portal-deployment-before,portal-identity-before,coder-env-before}.json`，0600。仅由统筹按其中原值恢复 Portal 的 volumes、首容器 volumeMounts 和身份 ConfigMap；Coder support-links 如需撤销，恢复该键的原值后重启 Coder。不要用旧清单覆盖其它现网字段，不删除 Namespace、数据库或 PVC，不恢复旧演示。

## 待执行：计算节点采集

`gpu-collector.pending.yaml` **尚未 apply**。它已修正源清单遗留的位置并补 utility 环境，限定 compute 节点、新 `lab-gpu-telemetry` Namespace，向 `lab-resources` 发布。没有 GPU 资源请求、hostPath、privileged 或宿主 Socket。

镜像及用户终端工具位于中央 `/home/jay1an/coder/development/target/review-r12f/`：

- `lab-gpu-collector-r12f.oci.tar`
- `r12f-import-gpu-image.py`（本目录 `import-gpu-image.py` 的同内容副本）

在控制节点终端复制并导入两台计算节点：

```bash
for gpu_node in 10.0.0.213 10.0.0.110; do
  scp /home/jay1an/coder/development/target/review-r12f/r12f-import-gpu-image.py /home/jay1an/coder/development/target/review-r12f/lab-gpu-collector-r12f.oci.tar jay1an@${gpu_node}:/home/jay1an/ || break
  ssh -t jay1an@${gpu_node} 'sudo python3 /home/jay1an/r12f-import-gpu-image.py --execute' || break
done
```

密码只在用户终端输入。导入不创建集群对象或分配显卡。两台均成功后由统筹部署本目录明确的五个对象，并观察两次真实采集/四卡读数；届时回填实际执行结果。若失败，只停止该新 DaemonSet；不要恢复旧遥测或删旧数据。
