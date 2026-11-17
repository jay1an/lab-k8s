# 原W4：只修真实App的后台刷新

沿用原树/分支，安全合入 `coordination-round13-review-v1`。读 `docs/reports/COORDINATOR-R13.md`，保留已通过的Home/标签文案和原组件测试。不要重做导航、身份模块或整包SHA。

统筹新增真实App回归 `web/lab-portal/src/tests/coordinator-r13-review.test.tsx` 已失败：编辑成员原因后触发refresh，Provider的setNonce→effect setLoading(true)→AppRoutes LoadingPage，输入节点为null。原测试只测useAsync，没有AppRoutes。按你报告宣称“不卸载表单”修到实际成立。

- 初次加载/失效身份和后台数据重取分开；写操作后的/me与列表刷新不卸载路由、不丢未保存输入，刷新前后都保留正确表单。
- 保留中央回归的功能断言并让它通过，不用改测试隐藏问题。补至少一个真实保存/刷新流程，确认服务端归一化后的已保存值能正确显示。
- 刷新与Home轮询共用有效的generation/取消机制，旧响应不得覆盖新账号或新保存结果；管理员详情轮询以被管理userId为边界，不能只靠home.status，401/403/卸载清旧请求。
- 保留有界轮询与失败提示，没执行器就只能显示处理中；不伪造READY。不换整套数据框架，不改W2契约。

只改W4范围，交 `docs/reports/W4-R13F.md`。跑相关回归/类型与必要浏览器证明，不跑旧全套矩阵；不读live私密、不现场写。通过后统筹先更新可用网页，不等待整个存储阶段。
