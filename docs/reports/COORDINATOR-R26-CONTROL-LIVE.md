# R26 控制服务已上线，计算节点镜像导入待用户终端执行

2026-11-28，新加坡时间。用户已完成控制节点导入，marker确认count=2、role=control。
统筹执行已准备的development_release_r26.py check/publish，两个服务rollout成功。

## 现场结果

- Portal使用c6ab93b9…，Runtime使用255c5247…，两者updated/available/ready均1。
- 正式HTTPS门户实际HTML引用`index-DqY0w9Up.js`、`index-6niGPuUO.css`，内容与已验生产包
  逐字一致；metadata来源157b9de、production、fixture=false、dirty=false。
- `/lab/signed-out`和`/lab/pools`静态入口200，匿名Policy `/me`401；不把SPA返回200当登录成功。
- r22a、r22b分别通过正常HTTPS OIDC登录，Coder与Policy UUID一致，两份个人盘READY，
  本人工作区与资源池接口200。A magenta-thrush-80和B ivory-minnow-13均running/connected；
  A旧a2仍stopped。检查结束只撤本次各自的Cookie，未注销用户已有浏览器。
- 原20份PVC UID/spec及两份运行Pod UID/Running完全保持，未重启、停止或删除工作区。
- 本轮不修改Policy/Coder/数据库/网关/用户文件/预算。新Home目录处理代码在Runtime已上线，
  普通工作区启动入口仍需下一步发布新模板；现有运行Pod不会自动获得新镜像或启动脚本。

这是实际HTTPS协议/接口/资产复核，没有声称在用户Mac浏览器里完成视觉验收；可以刷新门户
查看退出页配色和CPU资源池字段修订。证据在本包evidence/{public-live,member-live,preserved-live}.json。

## 下一步：两台计算节点导入同一开发镜像

在**控制节点终端**执行：

```bash
compute_bundle=/home/jay1an/coder/development/target/prepare-development-r26/compute-r26
for compute_node in 192.168.1.210 192.168.1.211; do
  scp -r "$compute_bundle" "jay1an@$compute_node:/home/jay1an/" || break
  ssh -t "jay1an@$compute_node" \
    'sudo python3 /home/jay1an/compute-r26/tools/host_import.py --bundle /home/jay1an/compute-r26 --role compute --execute' || break
done
```

两台各应`imported=true/count=1/role=compute/services_updated=false`。
只通过LAN复制既有1.7GB归档、sudo写入各自镜像缓存，不下载/部署/启停工作区。
脚本已随独立包准备，检查hostname/amd64/USER/原生固定引用后导入；控制阶段已用同一入口
完成真实导入。sudo及SSH密码仍只在用户终端输入。

收到结果后先核实两node缓存，再沿用现网模板变量扩充批准catalog、接入目录修复与应用能力；
不可用关闭VSCode/Jupyter的诊断profile直接覆盖现网，也不可重指旧环境ID。发布前确认目标
镜像具备flock及应用路径，避免启用未验证的fallback或虚假工具入口。
模板激活不自动重启现有工作区。真实新环境/跨Pod/PC/外网验证与受控网络接入仍未执行。
网络policy已server dry-run但本轮未apply，不能声称已经能ping或自由访问互联网。

所有worker暂无新任务，不新worker/自动消息/旧矩阵/SHA审计；保.kube、未跟踪W5报告和旧路由。
