# 原 W4：完成主题覆盖与创建页核心中文

继续原分支/工作树，在 `e55ce24` 后小修，不新worker。W3已验收合入中央56e0f16/08017e1，
同一模板的新版本e283bcd3-5c8e-4445-bac7-a6ee7b1b9101已上线：5项中文参数，无Scratch。
不用等W3，不改其产品/现网，保留自己未提交QA及已做的导航、旧版本提示改进。

## 1. 深色主题要覆盖实际组件与状态

目前仅在styles.css尾部追加覆盖，原浅色值/高优先级规则仍生效。中央实际CSSOM检查：

| 实际区域 | 前景 | 背景 | 对比度 |
| --- | --- | --- | --- |
| .quota-card | #e6edf3 | #fbfbfd | 1.14 |
| .request-summary | #e6edf3 | #f8f9fb | 1.12 |

这些正常文本本轮目标至少4.5；必须修到可读，不能把单测绿当视觉通过。
直接运行 `/home/jay1an/coder/tools/node/node-v22.20.0-linux-x64/bin/node
/home/jay1an/coder/development/scripts/review/r24-theme-check.cjs <你的repo>` 可复现两失败。
这是样式可读性检查，不是浏览器截图，不能以改判据/删节点绕过。

梳理并统一实际用到的额度卡片、申请规格摘要、筛选chip（含active）、表格/表单、
disabled/focus/hover、资源/GPU行、个人盘及管理员页面的背景/文字/边框。
原`.btn-secondary:hover:not(:disabled)`仍用浅底且优先于新增`.btn:hover`，也要处理。
不要继续给暗主题叠漏网的硬编码白色；用一致tokens替换或合理收敛旧规则。
`.shell`实际display:flex，新grid-template-columns无效；sidebar仍252px而报告称232px。
对真实布局修正，桌面与窄屏都要匹配实际使用的类/布局，不给未生效规则贴完成标签。
简化工作区/个人盘/资源三页的重复说明与视觉分割，保留必要未知/风险说明和已有操作。

## 2. 补齐本轮创建/工作区操作的中文

现补丁仍留下用户原帖中的核心英文：Workspace name、Need a suggestion、名称说明、
模板Parameters说明、Immutable、View docs，以及停止确认正文/Start/Update等主路径文字。
本轮范围内逐项补齐可见文本和a11y文案（“创建工作区 form”也应完整中文），
别只翻两个标题和按钮就把其余归到“设置页残余英文”。
保持用户名/生成名称/环境版本ID/型号/日志/终端/代码/表单值/URL原样，勿全局字符串替换。
W3已提供CPU（vCPU）/内存（GiB）/环境版本/计算节点/GPU数量；外框统一用词。
常用路径以外未翻译项按页列清单，不扩为完整上游Fork或改Go/认证/代理。

## 交付

交可审阅的本机改版候选，预览端口先探测，例如4390；不要使用已退役/旧4190入口。
若已有可达的Edge CDP，可用Node22内置WebSocket操作，不必另下Puppeteer；只有确实可用
才截图，工具/连接缺失明确标未做，不伪造图片，不为了截图下载大套工具。
少量样式/交互用例、类型/正式构建、补丁实际构建通过即停，不重跑旧全矩阵/SHA流程。
不操作现网/凭据/用户文件，不启停a1/a2。交 `docs/reports/W4-R24F.md`，
列实际覆盖、可读性结果、残余英文与预览命令；之后统筹直接验收。
