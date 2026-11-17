# 本轮网页反馈与处理

用户要求：快速交付功能、认真测试，取消例行整包SHA对账/重复发布封装。复用原W1/W2/W4，不新增worker；W3暂不启动。统筹只指导、合流、部署和验收。

## 已确认

- Mac浏览器实际报 ERR_CERT_AUTHORITY_INVALID；服务端新CA链/域名正确，当前浏览器与服务器时钟相差不到1秒。用户需要把公开根CA明确设为Mac受信任根，不是信任叶证书或忽略浏览器告警。
- 正式退出JSON缺 schema_version，且实际发布JS中的trustedIssuer是void 0。原19项HTTP协议测试没覆盖正式网页解析配置，所以不代表完整网页退出成功。W2修producer，W4修生产构建锚点并测正式组合；不只补一个字段就宣布修好。
- NodeCard把所有非fresh（包括unknown/不适用）的GPU遥测统一贴成数据过期，导致刚刷新也误报。不是把刷新按钮多点几次能解决。
- 物理GPU信息缺少新采集链；已登记2节点×2张T4不等同已核实的逐卡物理清单，显存/利用率不能硬编码。W1补采集，W4按来源展示。
- 用户明确要隐藏的是AI Agent/聊天入口，不是工作区连接Agent；Coder返回门户入口也需要补，官方配置/许可须按当前版本实测。

## 页面方案

移除计算节点CPU/RAM总和；顶部按GPU型号统计数量，每节点单独看CPU/RAM分配与实测条，每GPU看显存/用量。无GPU节点不显示GPU区；unknown/stale/unavailable准确区分。角色只列实际节点角色，NAS作为外部存储，不作为K8s节点。

个人额度用已分配/启动中预留/剩余表示。预留在工作区启动或变更处理中先占额度，确认后转为已分配，不双扣；释放仍等实际停止证据，不因GPU利用率0释放。Scratch用计算节点数据SSD、每工作区隔离与硬限额，随Pod销毁可回收、不保留承诺，重要文件写Home/NAS；当前未开放。

## 本轮执行

- [W4：先退出、再资源页](workers/R12-W4-portal.md)
- [W2：配置producer/登录恢复](workers/R12-W2-identity.md)
- [W1：真实GPU采集](workers/R12-W1-resources.md)

三者可并行，保持文件归属；W2/W4共享schema是现有的lab.identity-runtime.v1，不另起格式。报告只需改动、实际测试和剩余问题。worker不碰root/集群/真实库或私有凭据，统筹统一合流上线；不重启旧演示，不重新初始化A1账号/库。

临时换管理员：当前页面已显示Coder退出，先完成官方IdP end-session确认，再从门户重新登录r8-admin。也可用独立隐私窗口登录。callback含一次性code/state，不能直接重开旧链接；新鲜单次流程如果仍State mismatched则继续排查，绝不取消state校验。
