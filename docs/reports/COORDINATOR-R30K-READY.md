# R30K 已验收：门户摘要观测修订待单个 Policy 镜像导入

2026-12-01。仅接通 PortalProvider/StoragePage/OverviewPage 实际使用的 GET /me.home；
不会将已上线的后台采集成功冒充个人页面已完成。

## 已验证

- 原 W2 产品 bfff6c9、报告 f333920 已合流至 60c957712907b2902b80fc964f94a92ed6ad8dcd。
  handleMe 按本人 UUID 和当前卷复用现有 disk_usage、位置与 quota 用量组装。
- 中央在独立随机 PG 运行四个目标全部通过，无 skip：摘要与 /me/home 的 fresh/stale 观测、
  原采样时间及会话字段；missing/null 不造零；拒绝时不部分写位置；NFS 正例。
- 只构建 Policy，复用缓存，未下载。镜像 localhost/lab-policy@sha256:f5f034822cd25ba1139560beecdaee0c386d2a0b9b6c311b208f0bcb7e8618f3，约 178 MiB；
  linux/amd64、USER 65532:65532、revision 与来源一致；未做全包 SHA 审计。
- 单镜像导入器默认只读预检通过；单 Deployment image-only server dry-run 与 check 通过。
  本次基线 20 PVC、0 运行工作区；Portal/Runtime 原 Pod 配置另存只读基线。
  两个 observer unit 仍 active/running，本轮未重新安装或启停它们。

## 用户终端一步

仅在 lab-control-01 执行，sudo 密码只输入终端：

```bash
sudo python3 /home/jay1an/coder/development/target/prepare-policy-r30k/tools/host_import.py \
  --bundle /home/jay1an/coder/development/target/prepare-policy-r30k --role control --execute
```

预期 imported=true、count=1、services_updated=false。此命令只导入节点镜像缓存，
不会发布服务。当前尚未导入或发布新 Policy，不让用户重复运行旧 R30 双镜像/后台安装包。

## 导入后的统筹续接

核对真实 checks/imported.json 后：

```bash
python3 deploy/coder-candidate/home-pilot-r22/operator/policy_release_r30k.py check \
  --bundle target/prepare-policy-r30k
python3 deploy/coder-candidate/home-pilot-r22/operator/policy_release_r30k.py publish \
  --bundle target/prepare-policy-r30k
```

只滚动 Policy；没有新迁移，不再备份/重跑 0026，不改 Portal、Runtime、helper、模板、
observer 配置/身份、预算、用户文件或路由。随后正常 OIDC 会话核对三账号 /me.home 与
/me/home 及管理员目标观测；确认实际消费字段并保留原时间/未知语义，不声称盘空。
检查 Portal/Runtime 配置、两采集服务、PVC 和运行工作区基线保持。

证据位于本机 target/prepare-policy-r30k：SOURCE_REF、images.json、PLAN.json、
checks/QA.json、evidence/protected-services-before.json。制品、私密输入及备份不入 Git。
源码和操作记录只做本地提交；推送方式尚未明确，未推远端或擅改 main。
其他 worker 无新任务，不新开 worker。
