# 原W2：E1已通过，本次只关闭E6

14cfcb7已通过E6验收，连同E1，A批现已关闭。当前按[B批](R6E-W2-B-origins.md)
继续；本页仅为历史，不再返工已通过清理。

继续`worker/w2-round6-auth-evidence`，当前`f8d7267`；保全工作树，不新worker/分支。
先读统筹`docs/reports/COORDINATOR-R6E-A.md`最新记录。E1六行四凭据矩阵已经独立复验通过，
不重做登录/注销/权限功能，不扩展B/C。本次只完成下面原E6的未决项。

## 1. kill后回收，修实现或交外层回收的真实证明

`start_coderd`的首次wait抛TimeoutExpired后仍只有kill，没有后续wait。
你的测试`fake.waits >= 1`计入了**kill前超时的那次wait**，因而错误实现也过。
统筹已复现wait顺序只有before-kill，而worker测试仍判通过。
可以在helper完成kill→wait，或使用外层登记/清理最终回收；后者需交main级证据，
不能在只调helper、根本没执行外层清理的测试里声称回收完成。
断言事件顺序或wait发生时killed=True，覆盖Coder/Keycloak及普通terminate路径，别只数调用次数。

## 2. Ctrl-C必须发生在实验仍运行且已拥有资源时

当前固定sleep30后发SIGINT，不先poll；已经正常退出的假子进程returncode=0也能通过测试。
因此“exit0、没新增库”不能证明真实中断被处理。不要把固定sleep加长来修。
用有界就绪标记/握手，确认真实Keycloak、Coder已启动且本次随机库存在、父进程仍活着，
再发送SIGINT。记录信号前poll=None、资源归属、信号后退出结果和本次资源无残留。
应有可观测中断证据；默认KeyboardInterrupt产生130/-2也可以正常作为取消，不强制exit0。
同时检查本次子进程已退出回收和本次随机库已删除，不只比较所有auth5库的前后集合。
不杀其他进程，不按prefix扫删，不让测试兜底清理掩盖被测脚本没清理；失败后可兜底但要判失败。

## 3. 将独立config/cache真正写进被测源码

报告说已隔离，但当前`start_coderd`没有global-config参数或cache配置，全文也无相关设置。
统筹包装器替测试注入的独立路径不是你的实现。给自己的Coder子进程显式指定
`--global-config <本次OUT下目录>`和`CODER_CACHE_DIRECTORY=<本次OUT下目录>`，
不改HOME/系统配置/用户现有CLI配置或共享依赖。测试核对实际argv/env，报告准确路径和版本。

## 保留已通过内容，给小而完整的交付

0700/0600输出、CREATE成功后登记、DROP失败令main非零都已接受，不重写它们。
`scripts/review/r6ea-cleanup-claims.py`已独立证明两个测试假阳性；它是统筹验收代码，不修改它来凑绿。
增强你自己的cleanup测试，使“kill后没wait”和“发信号前已退出”两个反例都被拒绝。
然后实际跑正常结束、启动失败/强制kill、真实Ctrl-C、DROP失败结果；每项给本次资源计数。
若采用外层回收设计，给对应main级故障注入而不是迎合只测helper的旧probe。

更新`docs/reports/W2-R6E-A.md`与必要源码/测试，精确source_ref、完整命令和实际证据。
本批正确完成后A才关闭，随后再做B来源限制和C有数据迁移；当前不要实施后两批。
只用已就绪官方Coder/Keycloak/JDK、自己的loopback服务/随机库；不需新工具或模板。
root、集群写/server dry-run、真实库/账号/已有Keycloak、网关/DNS/TLS、NFS/配额、
部署切流不做；4190和旧平台保留。生成环境/凭据不入Git，统筹继续只指导/合成/验收。
