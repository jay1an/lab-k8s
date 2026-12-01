# R30K 已上线：门户实际摘要的磁盘观测接通

2026-12-01。已核实用户终端生成的真实导入记录：imported=true、count=1、role=control，
镜像精确匹配本次 Policy。单目标 check/publish 成功，Policy f5f03482 已 Ready/Available。

## 实际验证

- r8-admin、r22a、r22b 分别通过正常 OIDC 会话登录。门户 LiveApi.getMe 实际读取的
  GET /me.home 与 /me/home、管理员对应用户详情的 quota、disk_usage、位置等逐字段一致；
  原身份和 CSRF 字段仍在。匿名 /me=401，普通成员访问管理员详情=403。
- r8-admin 旧 NFS 盘真实内核用量 4096 B（4 KiB）、fresh/project_quota，位置为
  lab-control-01 /data/lab-storage-platform/users；此账号并未迁入 Longhorn。
- r22a/r22b Longhorn 位置观测均 fresh，真实副本在 lab-t4-01 /data/longhorn。
  工作区现已全部停止，文件用量仍为 2026-11-29 的旧 Agent 样本，保持 stale 与原时间，
  不把历史 0 B 宣称成磁盘当前为空，不以位置采样时间给用量续期。
- 当前真实 PVC 为 A=1Gi、B=100Gi，均 Bound；B 历史 Agent 样本的 total 仍约 2Gi。
  这是本次读到的既有容量和旧样本，本轮未扩容或改变容量；不要沿用历史 B=2Gi 作现状。
- 以这三份真实 /me.home 载荷渲染实际 HomeCard，3/3 测试通过：显示数值/来源、
  数据节点与路径，以及 Longhorn 历史采样说明。只做组件渲染，未重做真实浏览器截图。
- Portal 仍为 a3e2994 production/fixture=false/dirty=false；Portal/Runtime 的部署 UID
  与整个 Pod 配置保持。两个 observer 服务 active/running，未重装或重启。
- 发布器及独立核对均确认 20 份 PVC 的 UID/spec 保持，运行工作区仍为 0；没有启停任何
  用户工作区、改用户文件/配额、重跑迁移/备份、改 helper/模板/网关/网络。

## 复现与证据

```bash
python3 scripts/review/r30k-live-summary.py
python3 scripts/review/r30k-run-portal.py
python3 deploy/coder-candidate/home-pilot-r22/operator/policy_release_r30k.py check \
  --bundle target/prepare-policy-r30k
```

证据在 target/prepare-policy-r30k 的 checks/{imported,published,QA}.json、
evidence/{portal-summary-live,policy-live}.json 与 checks/portal-live-render.log。
只保存脱敏 Home/角色与公开构建信息；会话、CSRF、密码不进证据或 Git。

门户个人磁盘页刷新后可验收用量、来源、数据节点及原采样时间。本轮无需再执行终端命令，
所有 worker 暂无新任务。继续保留旧 NFS 和兼容路由，不在本轮迁移管理员个人盘。
已完成本地 Git 提交；推送方式未明确，未推送远端或擅改 main。
