# R31Q：W5通过，新统一包待控制节点导入三个镜像

2026-12-02，新加坡时间。W5-R31P验收接受，专用QA实跑通过。全部worker本项结束，不再派工；现在仅差用户终端的节点镜像导入，随后统筹续接已准备的控制更新与NAS联合验证。

## 具体制品与已做检查

新包：`/home/jay1an/coder/development/target/prepare-control-r31q`。构建来源`513da966ac611de1e1169d57a91f583a05759201`，产品等同W5冻结`c7608b54083355224d88ea1ce55d753dcd06d33c`；旧R31M包及其HOLD保留，不复用旧镜像。仅缓存本机构建，未下载，未做全包SHA审计。

| 镜像 | manifest digest | 约MiB |
| --- | --- | --- |
| Policy | sha256:1bc6f60202714d1f0cf3493ec10240c858af605a3363ab859b68b4b1f1d2747a | 177.6 |
| Runtime | sha256:d1c59d23df09ab594bd7ddd70ab384deac4e77dc542f371d50b21a82947b299c | 173.3 |
| Portal | sha256:a50d213bc6d557d1595ae0eef6769f6300f3fdda49f970a1c9db055ae7e78885 | 21.5 |

- 正式Portal构建/类型/正式包检查通过；metadata为production、fixture=false、dirty=false、source_verified=true，ref与制品一致。
- 三OCI的linux/amd64、非root USER、准确引用及版本来源默认inspect通过，尚未实际导入。
- 三Deployment新镜像及Policy限定A/B的`LAB_PUBLIC_VOLUME_CLAIMS`一起server dry-run通过，prepare/check通过。原来是默认空配置，只有新源码还不足以提高实际公共PVC配额，故批准设置明确进入计划。
- 操作边界8/8通过：只改镜像与一个批准配置、保原Secret引用、拒额外owner、拒无关配置漂移、错误导入计数拒绝、首项失败停止、发布顺序、check无写及旧HOLD拒绝（部分在同目标中）。未重跑已过平台矩阵。
- 最新只读基线3节点Ready、20PVC、0运行用户工作区。源PV/PVC、Home容量、数据库/observer及网关均未改。

## 用户终端一步

在lab-control-01执行；sudo密码只输入终端：

```bash
sudo python3 /home/jay1an/coder/development/target/prepare-control-r31q/tools/host_import.py \
  --bundle /home/jay1an/coder/development/target/prepare-control-r31q --role control --execute
```

只导入这三个控制镜像，不更改服务、Home或网关；计算节点不用导入新镜像。最后应为`imported=true`、`count=3`、`role=control`、`services_updated=false`。

## 导入后的续接

先核对新包真实`checks/imported.json`，不能拿旧包count代替。执行：

```bash
python3 deploy/coder-candidate/home-pilot-r22/operator/control_release_r31.py check --bundle target/prepare-control-r31q
python3 deploy/coder-candidate/home-pilot-r22/operator/control_release_r31.py publish --bundle target/prepare-control-r31q
```

按Policy→Runtime→Portal滚动，Policy只添加批准A/B的models/datasets；Runtime按正常投影收敛Namespace额度，**不人工改Quota**。核实实际Home仍A1Gi/B100Gi且公共计账后分别3PVC/3Gi和3PVC/102Gi，个人额度及计算资源保持原值，再重新预检公共NAS清单。

包内nas/public-nas.yaml仍仅候选，4PV/4PVC未创建，NAS权限/读写拒绝尚未现场验证；template/workspace-template.tar为33文件源码包，尚未上传/激活。后续按原受控模板/批准版本流程接入；不因本次镜像更新自动重启或更新用户工作区。需要实际工作区检验时使用联合确认的实例，不能偷换已有用户构建。

本轮没有新迁移、没有observer重装、没有宿主/NAS目录修改或DNS/TLS/网关调整；只有上面镜像缓存一步需要终端sudo。制品及私密计划在ignored target，不入Git。小轮本地提交，**整轮功能调通并验收后**才推远端工作分支，main仍经PR；此次尚未推送。
