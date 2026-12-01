# 原 W5 R31H：已合流工作区观测与公共 NAS 候选验收

现在可以开始，仅原W5工作。W1–W4本轮都已交付，W2最后两处状态已由统筹复测通过。

## 固定版本与边界

- 被验收的完整中央产品ref：**15efad4501f321c968d0503776fa39289139d746**。
- 仓库：`/home/jay1an/coder/development`，原分支`integration/review-round6-closeout`。
- 沿用原W5会话/目录，不新开worker/子agent/分支/worktree，不reset/覆盖中央或他人修改。
  可直接只读中央源码；若需隔离副本，安全导出该ref到自己的临时目录，复用已有依赖，勿下载。
  后续统筹的文档/QA提交不改变产品。开始/结束都核对上述ref之后的相关产品目录无额外改动。
- 仅可新增自己的验收脚本/报告；不直接修产品或联系其他worker，不自行部署、导入、root、
  连真实账号/库/Secret/集群/NAS，不读个人文件或启停用户工作区。不触`.kube/`、私有目录和旧报告。
- 本轮只验R31，不重跑历轮平台/备份/全矩阵，不做全包SHA，不安装新浏览器或拉新镜像。

先读 `docs/coordination/R31F-SHARED-CONTRACT.md`、`docs/reports/COORDINATOR-R31G-ACCEPTED.md`。
最终W2产品657f1bb已合入feff2d4，完整ref以上述15efad4为准；旧R31F报告中的等待/失败是历史。
线上尚未部署R31，旧工作区尚无新metadata；个人B盘已100Gi不代表门户新运行卡已上线。

## 已有最小复现入口

```bash
cd /home/jay1an/coder/development
python3 scripts/review/r31-producer-boundaries.py --source /home/jay1an/coder/development
python3 scripts/review/r31-review.py \
  --w1 /home/jay1an/coder/development --w2 /home/jay1an/coder/development \
  --w3 /home/jay1an/coder/development --w4 /home/jay1an/coder/development
```

第二个使用自有回环PG/随机库并清理，actual W1→Policy HTTP→Portal组件；另验Runtime/NAS清单/
普通用户CLI安装段。产物在`target/review-r31-chain`，全是临时/合成输入，无需真实凭据。
若用导出副本，把四个--wN路径换成副本；Node依赖用已有`web/lab-portal/node_modules`只读复用。
Go工具`/home/jay1an/coder/tools/go/bin/go`，Node工具目录`/home/jay1an/coder/tools/node/node-v22.20.0-linux-x64/bin`；
离线GOTOOLCHAIN=local/GOPROXY=off。必要目标必须实际执行，skip不计通过。不要改判据遮错误。

## 独立验收重点

1. **实际生产者到消费者。** 不手造一份刚好符合各端的不同fixture；真实workspace-status
   输出进handler，真实HTTP响应经LiveApi/显示链检查。CPU按实际经过时间差分，分数额度、
   无限/未知清楚；内存含缓存口径正确；Home路径/volume固定，磁盘bytes与GPU MiB→bytes正确。
2. **原问题关闭。** 官方样本过期时outer与CPU/内存/磁盘/有效GPU行状态一致，原值/原时间不改；
   mismatch、unknown、fresh空集合、坏GPU行应unavailable，不能显示“已核对0卡”；none只真0。
   无样本/故障为null或历史，不造0、不拿节点全卡兜底。真实GPU分配/隔离本轮未验证，必须另列。
3. **本人隔离和有界。** 匿名401、跨用户404；同owner不同工作区、换build/Agent、缺标识不串样；
   首条build读到metadata共用5s预算，超时不续期；不做列表N次远程采集，不给前端高权token。
   在既有runner上增加少量真正覆盖缺口的用例即可，勿为完整性重做旧权限体系。
4. **NAS批准完整链。** 用合成配置/请求验证实际Policy Decide→Runtime，批准owner只读
   models/datasets正例、未批准owner/旧宽泛名单/改rw/别人Home/备份负例；不能仅手填
   PublicVolumeClaims给准入再称接通。配置默认空，来源是服务端owner批准，非模板自报。
   实际Home约束存在时仍接受公共只读卷；regular/init/ephemeral和PVC引用/volumeMount都只读。
   4PV准确claimRef绑定，Retain/ROX/CSI ro/固定NAS子目录，不挂整棵NAS或暴露备份。
5. **页面状态与并发。** 100Gi扩容+1.9Gi旧采样不画当前bar/不伪造free；正常98.4Gi文件系统
   开销不误判旧扩容；新fresh自动收敛。可见页温和刷新、隐藏暂停、焦点事件合并、乱序/隐藏/
   关闭/换账号/新build的旧响应不覆盖新结果；刷新失败保留原时间并说明历史。
   GPU须展示UUID/型号/显存已用/总量/利用率，0与unknown区分，规格与用量分开。
6. **模板安装。** 现有镜像PATH保留，普通终端与metadata能调用CLI，固定volume/owner/workspace
   注入；W1和模板脚本一致（比较内容即可）。不凭源码字符串存在宣称实际执行。
   现有startup段临时目录哨兵已能复用。使用已有离线工具做必要Terraform验证，不重新下载。

## 交付与完成标准

写中央 `/home/jay1an/coder/development/docs/reports/W5-R31H.md`，必要新增QA放你专用的
`scripts/review/w5-r31h-*`；只明确提交自己新增验收文件，保留其他暂存和未提交修改，不推main。
报告必须含：固定ref、实跑命令、通过/失败/skip、最短复现与责任文件，以及源码验收结论。
截图没有实际拍就不列；静态/组件/合成证据不能叫真实浏览器或生产成功。

发现明确问题及时交最小复现，不自行扩大范围或直接修W1–W4。没有阻断即可判源码候选通过；
真实NAS目录权限与挂载、真实GPU可见性、冷/热启动新样本仍属上线后的联合验收，明确未执行，
不因此去操作生产。旧运行工作区更新模板须用户择时，不能自动重启。
