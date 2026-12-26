# R85 接手和维护

以 [接手指南](../operations/HANDOVER.md)为起点，按日常故障拆分。下表指向当前源码。上线版本与运行限制见[当前状态](../STATUS.md)。

| 任务 | 维护入口 | 避免的故障 |
| --- | --- | --- |
| 修改学生额度 | [Policy 目录](../../services/lab-policy/internal/model/student_access.json) · [共同用例](../../services/lab-policy/internal/model/testdata/student_access_cases.json) | 表单、服务器、后台任务和数据库对同一档位作出不同判断 |
| 修改门户接口 | [契约索引](../../contracts/README.md) | 漏记路由，或手写网页类型和真实响应逐渐不一致 |
| 更换值班人 | [部署身份与打包](../operations/OPERATOR.md) | 依赖原开发者家目录、开发仓库、未提交的文件或系统碰巧装好的库 |
| 处理开通失败 | [交付任务](../../scripts/operations/r79/worker.py) · [实验盘](../../scripts/operations/r79/student_disks.py) | 两名学生交错开通时复用另一人的配置。重试要先查已交付的卷与授权 |
| 论文附件中断 | [续传与草稿](../../deploy/coder-candidate/r45/thesis/lab_papers/README.md) | 丢失已收分片、覆盖同名附件、用旧页面覆盖他人刚保存的修订 |
| 工作区无法创建或停机 | [Runtime](../../services/lab-runtime/README.md) | 在核对归属前做授权决定，或把停机请求被接受当成已完成 |

## 开发机复验

依赖和工具见[本地验证](../../scripts/review/README.md)。账号和网盘测试使用临时账号、数据库及本地服务，不依赖生产凭据。保留完整 Git 历史供固定版本的文件服务构建使用。

```bash
python3 -IBu scripts/review/check.py --committed --only docs ops accounts
python3 -IBu scripts/review/r79/package.py
python3 -IBu scripts/review/check.py --committed --only policy http runtime student --race
python3 -IBu scripts/review/check.py --committed --only portal cloud --browser --nextcloud
```

## 验证过的边界

- 用空的操作员目录从已提交文件打包，自检覆盖训练、开盘和两种文件服务布局。旧后台包继续按其自身的清单核对。操作员信息由部署时绑定，代码内不再要求某个具体用户名。
- 在隔离的 Keycloak、Coder 和 Policy 注册学生，使用浏览器完成首次登录。对备用 Coder 实例的账号操作，回到主实例验证。运维测试隔离 HOME 和 KUBECONFIG。首次排查时，模拟客户端曾向真实集群查询不存在的测试命名空间，只有读取请求。已加入防止测试使用真实连接的检查。
- 接口检查覆盖 7 份文档、69 条路径、82 个公开方法。对一组真实隔离 HTTP 响应再验证字段和权限，不能把登记覆盖率当成每个方法都做过端到端测试。
- 在临时 Nextcloud 中断上传，换一个浏览器会话后拒绝了内容不符的文件。重选原文件只补传剩下的 9 字节。导入网盘项目和训练结果后，撤销网盘挂载或更改源文件，论文里的附件仍可读。审核、撤回、回执和导出在隔离目录验证。
- 工作区准入先做本地检查。停机请求核实账号、工作区和启动编号。模拟失去租约、账号暂停失败、存储中断、控制器重启和旧挂载残留。单人撤权工具保持默认关闭，日常毕业仍先提示管理员确认空闲。
- 在 01 切换了读取凭据的维护程序。沿用原有每小时检查和到期前两天续期机制。切换后的定时检查通过，未到更新窗口时跳过签发。没有新建定时任务。
