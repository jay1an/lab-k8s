# R12 验收：登录退出通过，采集与界面需收尾

2026-11-17，新加坡时间。已合流原 W1/W2/W4；**W2通过，W1/W4部分通过，整轮尚未通过。** 不新增worker、不做整包SHA或发布封装。

## 实际结果

- Go的Resources/collector测试、前端类型检查、相关4文件 **23项测试通过**。
- W2真实导出JSON与当前W4配置读取器组合 **5项通过**：正确输入成功，缺版本/缺锚点/串issuer/串回跳拒绝。
- 正式构建带W2环境成功；反例却失败：**不传可信issuer也构建成功**，产物再次出现 `trustedIssuer:void 0`。
- **真实浏览器9项通过**：成员/管理员身份与角色、刷新保持、真实三节点页面、完整退出、另一浏览器身份不受影响、重登需账号密码。Mac证书信任已生效，没有TLS绕过。
- 浏览器仅在隔离context中载入新前端/W2配置，后端使用真实A1 HTTPS。**线上前端和配置尚未替换**。记录 `target/review-r12/live-browser.json`，新资源页截图 `resources-live-new-frontend.png`。
- 将实际A1快照形状回放新资源页，并补一个异构型号用例，结果和截图在 `target/review-r12/{portal-replay.json,resources-replay.png}`。回放不是新硬件实测。

## W1：三项启动/接线问题

1. collector默认值、发布清单/RBAC写 `lab-coder-telemetry`，候选Resources实际读取 `lab-resources`；照交付上线仍读不到数据，并会写旧命名空间。
2. NS声明baseline，但Pod有 `/dev`、宿主bin/libs三个hostPath。baseline禁止hostPath，不能据非privileged判断可启动。现场已有 `RuntimeClass nvidia`，优先用正确设备运行时，不降低策略硬放行。真实NVML访问仍待联合。依据：[Kubernetes标准](https://kubernetes.io/docs/concepts/security/pod-security-standards/#baseline)。
3. Dockerfile说明以 `services/lab-resources` 为context、COPY collector；该路径是源码目录。已复现 `go build -o collector ./collector` 把二进制写进目录的 `collector/collector`。照该context构建，入口目标会是目录，不能启动。

CSV解析已过，只补这些问题及一次“采集→发布→读取”测试。

## W4：四项收尾

1. 缺trusted issuer仍能成功生产构建。已有例子/build args不足，补简单的必需输入检查；正确输入的真实退出已过，不重做认证模块。
2. 实际control节点 `physical_gpu_count=null`、capacity/allocatable GPU=0、devices=[]；页面只在physical=0时隐藏，仍显示GPU区。回放已复现；原测试用了不同形状。连同无意义的逐卡展开按钮修正，不能全局null变0或隐藏失联GPU。
3. 每个型号卡片重复使用全体allocated/remaining。回放Tesla-T4×3和另一型号×1，各自均显示“已分配0、余量4”。全体数应单列一次，无证据不编造按型号分配数。
4. AI隐藏未完成：v2.38.7 Navbar依据 `permissions.createChat` 显示Agents，报告未证明 `CODER_AI_GATEWAY_ENABLED=false` 会改变它。返回门户配置方向可用，AI隐藏仍需实际方案，不能转给暂停的W3就算交付。源码：[Navbar](https://raw.githubusercontent.com/coder/coder/v2.38.7/site/src/modules/dashboard/Navbar/Navbar.tsx)、[显示条件](https://raw.githubusercontent.com/coder/coder/v2.38.7/site/src/modules/dashboard/Navbar/NavbarView.tsx)。

用量条、去CPU/RAM汇总、角色过滤、NAS外部存储、unknown不误标过期等方向通过，不要求重画整页。

只原W1/W4按R12F任务继续；W2关闭、W3暂停。没有部署采集器或改现网前端/网关/节点配置，不恢复旧演示。
