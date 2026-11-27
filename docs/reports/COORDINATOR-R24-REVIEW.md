# R24：W3通过并上线模板，W4可读性/核心中文返修

2026-11-27。读取W3 bd061ee（产品c24e834）、W4 7f8354e（产品e55ce24）报告及源码。
无需新worker；只原W4继续R24F，W3/W1/W2/W5本轮无新任务。

## W3已接收

中央合入56e0f16/08017e1。公开Scratch数据源与挂载/PVC分支确已移除、内部固定0，
参数名/值/配额语义保留，中文名称与描述、个人盘metadata存在。
Home init显式workingDir=/，以注册UID/GID创建/移除探针目录；没有增加root/hostPath能力。
受控init/准入相关Go检查通过，Terraform validate/fmt及中央import五项mock通过。
statvfs测试首次动态used比较发生时间竞争，复测通过；采样值不当作强一致性证明。
固定WorkingDir消除可疑隐式建目录路径，但未将其夸大为真实CRI根因重演或根0777已收敛。
W3再次写了静态版本白名单交接，统筹已改为实际批准模板映射/官方build校验，不返工产品。

## 新模板已实际上线

复用已验证的官方上传/维护会话流程，从中央真实源码打新tar、目录条目先于文件，
上传新file并创建同模板新版本；未复用旧file_id、未改Policy数据库。
active现为 **e283bcd3-5c8e-4445-bac7-a6ee7b1b9101**，替换2a17498c；旧版本保留。
正常r22a成员API已实读新rich-parameters只有5项：CPU（vCPU）、环境版本、内存（GiB）、
计算节点、GPU数量，无scratch_gib。既有变量保持，原20PVC/2运行Pod检查通过，
a1/a2仍e443/running/Agent connected，未重启、改预算、磁盘或用户文件。

证据 `target/prepare-template-r24/template/{prepared,parameters,activated}.json` 与
`evidence/member-verified.json`。用户刷新新建页即可使用新参数；已打开的旧表单需重载。
Runtime init修订已过源码验收但**本轮尚未发布新Runtime镜像**，待后续与UI更新统一准备。
原用户dev目录仍是上一轮修好的31011/0700，不重复运行repair，不动运行实例。

## W4尚未接收/部署

深色主题与中性更新提示方向符合用户要求，但只追加94行覆盖留下可复现低对比度：
quota-card浅底/浅字1.14:1，request-summary1.12:1；正常文字目标4.5。
原按钮hover的高优先级浅色规则、chip、disabled、其它表面也需完整覆盖。
新grid列规则落在flex壳层不生效；实际sidebar252px，与报告232px不符。
中央 `scripts/review/r24-theme-check.cjs` 两项均失败，明确只是CSSOM检查，未称真实截图。

Coder补丁只改部分标题/按钮，创建页名称/建议/Parameters正文/Immutable/View docs及
停止确认正文等用户点名核心英文仍未改；不属于泛称的“设置页等残余英文”。
未合入、构建或部署W4候选，不覆盖现有可用门户。给原W4 `R24F-W4-readable-theme.md`。
本轮无真实浏览器视觉验收，下一轮先交可审阅预览；不用缺截图工具冒充已验网页。
