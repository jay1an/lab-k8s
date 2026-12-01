# R31S：查询异常修订通过，最后单个Policy镜像待导入

2026-12-02，新加坡时间。原W2源码072a4dd/报告679809e已独立复测并合流至cba3992/3845fb1。只在handleWorkspaceUsage解引用前加入binding==nil；没有改Store、权限、配额、NAS、模板或其它服务。

## 验证与制品

中央回环私有PG执行三个定向目标，无skip，全通过：

```bash
python3 scripts/review/r31s-unbound-usage.py
```

认证无绑定404、匿名401、跨owner404及原本人有效数据/未知数据语义保持；此前500已在源码中关闭。测试库及进程已清理，没有重跑已过NAS/配额/前端/W5矩阵。

新包`/home/jay1an/coder/development/target/prepare-policy-r31s`，源3845fb17a41991796c8e028c14a0a0200bf09811。Policy镜像`localhost/lab-policy@sha256:94a77d308791b3d595f18bd33fbbcf80a13bfdf2241e97a870a8f1ab51a9c24c`，约177.6MiB，linux/amd64、USER65532:65532、来源标签一致。复用缓存构建，未下载/全包SHA。

单镜像默认inspect、单Policy image-only server dry-run及prepare/check通过；基线24PVC/0运行工作区。Runtime/Portal完整Pod配置已单独保存，当前公共批准env仍保留在Policy原配置中，本次只换镜像，不重新设置批准/配额。没有新迁移、observer安装、模板发布或网关变更。

## 仅一个终端步骤

节点镜像缓存仍需用户终端sudo，密码只在终端输入：

```bash
sudo python3 /home/jay1an/coder/development/target/prepare-policy-r31s/tools/host_import.py \
  --bundle /home/jay1an/coder/development/target/prepare-policy-r31s --role control --execute
```

最后应`imported=true,count=1,role=control,services_updated=false`。不要重复导入R31Q三个镜像。

实际新marker后统筹复用已验证的单Policy发布器（文件名为R30K，但仅执行指定新包的单镜像更新，无旧轮迁移/任务）：

```bash
python3 deploy/coder-candidate/home-pilot-r22/operator/policy_release_r30k.py check --bundle target/prepare-policy-r31s
python3 deploy/coder-candidate/home-pilot-r22/operator/policy_release_r30k.py publish --bundle target/prepare-policy-r31s
```

随后用正常会话实测匿名401/随机无绑定404/跨owner404，核本人正常页面、公共Quota/PVC、保护服务及新模板保持；不再启停临时工作区或重做已通过NAS挂载。当前尚未实际导入/发布此修订；R31R的NAS和采样主链已在现场通过，不混淆两种状态。

## 本轮GitHub保存

R31整轮功能源码（资源采样、磁盘显示、公共NAS、受控配额及最后空值修订）已验收合流，达到用户所说的大进展保存点；**已实际推送**工作分支integration/review-round6-closeout至origin，随后ls-remote精确核对远端为`17fc6b1c466965d5034a945751869a18978ac31b`。main仍`b5d76d170bf25b2e662d1a655b5cacbbfa9863ea`，未改main、未创建或合并PR。

代码保存地址：[GitHub工作分支](https://github.com/jay1an/lab-k8s/tree/integration/review-round6-closeout)。本条推送结果说明是后续本地小轮记录，不为说明文字再次推送。

小轮仍只本地提交。目标制品、真实凭据、.kube/.ssh不上传，指定私密/target跟踪数为0。远端源码保存不代表这最后一个Policy补丁已经在现场安装；实际安装仍按上面的终端步骤续接。全部worker暂无新任务。
