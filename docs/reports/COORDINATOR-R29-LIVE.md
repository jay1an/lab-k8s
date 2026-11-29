# R29：管理员个人磁盘修订已上线

2026-11-29，新加坡时间。用户终端导入结果已核实：control、imported=true、count=2，
与本次 Policy/Portal 镜像精确匹配。统筹执行 check/publish 成功，两个 Deployment 均就绪。

## 发布范围

- Policy R29：cb77e42e…；Portal R29：f8821ce7…；产品来源 `81f6984`。
- 管理员详情读取目标用户当前卷的持久用量；不会触发管理员批量远程采集。
- 页面统一为个人磁盘，退出独立 SSD 的旧入口；READY 历史任务编号不再显示为处理中。
- Runtime R26、模板 c2e8547b、已安装 R28 helper 保持，未改 NAS/Longhorn/网络/网关。

## 现场验证

- 正式 HTTPS 门户返回新 JS `index-BhE2rdjZ.js` 与原 CSS `index-6niGPuUO.css`，
  实际内容与已验收生产包相同。metadata：production、fixture=false、dirty=false、来源一致。
- 匿名 `/me` 401。管理员与两成员均经正常 HTTPS OIDC 登录，身份及 Lab 角色校验通过。
- r22a/r22b 个人盘均 READY、仍为 1/2 GiB；成员读取后，管理员详情返回同一卷的
  total/used/available/observed_at/source，均 fresh；普通成员访问管理员详情仍 403。
- 本次两份既有采样的 used_bytes 均为 0。这是现有采集结果，本轮只验证接线一致，
  没有独立遍历文件、验证计量准确度，也不据此断言个人盘没有文件。
- blush-mollusk-13 与 ivory-minnow-13 仍 running/connected；旧 r22-home-a2 仍 stopped。
- 发布前后 20 份 PVC 的 UID/spec 和两个运行工作区 Pod 的 UID/Running 均保持。
- 本轮未重做真人浏览器点击/截图；正式资产与真实身份接口已核，页面状态渲染由本轮 7 项目标测试覆盖。

测试会话结束仅退出各自会话，不撤销用户现有浏览器登录。未启停任何用户工作区，
未扩容/迁移/删除磁盘，未改额度、个人文件或数据库结构。

证据：`target/prepare-storage-r29/checks/published.json`，
`evidence/{deployments-live,public-live,member-admin-live}.json`。
无需新的终端步骤或 worker；用户刷新管理员成员页验收即可。
