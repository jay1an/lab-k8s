# R6C：只剩W1保全与W2鉴权收尾

基线`coordination-round6-closeout-v1`，来自`integration/review-round6-joint`。
先读`docs/reports/COORDINATOR-R6J.md`、AGENTS及对应R6C提示词。原28场景已通过，
W3/W4本轮本机验收通过，没有新任务；不新增worker/代理，不重做门户和Runtime逻辑。

W1、W2在各自干净工作树从共同标签建`worker/w1-round6-closeout`与`worker/w2-round6-auth`，
保留旧分支/未提交内容/旧包，不reset。实现仍由worker做，统筹只合成、验证与指导。

| Owner | 剩余任务 |
| --- | --- |
| W1 | 真实Coder schema的DB核验、同名PV引用、最终共同ref重建包 |
| W2 | 去掉未声明旧envFrom，完成成熟IdP+官方OIDC与5位密码实际证明、非空数据scoped token测试 |

接缝继续沿用ROUND6-JOINT：PVC/挂载不再改名、Coder3000、Policy8099/8100分离、
官方v2.38.7原始成品、无scheme app hostname、Premium/Scratch关闭。W1修PVC.volumeName，
不要让W3跟随错误卷名。原生连接真实验收仍待后续候选，不把本机认证/结构验证当PTY/IDE通过。

统筹已提供真实可执行的用户态工具，无需root或再等下载：
`/home/jay1an/coder/development/target/review-round6-joint/auth5-inputs/`。
Java/Keycloak版本命令均已退出0；来源/完整SHA与路径见COORDINATOR-R6J和R6C-W2。
只读复用JDK；Keycloak复制到W2自己的忽略目录后运行，避免污染共享工具缓存。

当前补测：`r6j-database-probes.py`（真实Coder schema/合成dump恢复）、
`r6j-policy-environment.py`（实际清单合成/真实Policy进程，3000正例已过、旧Secret依赖未过），
以及W3的`check-scheduling.sh`（PV volumeName未过）。不得改统筹用例来凑通过。

新设/重置5位必须实现或交明确真实失败；直接写Coder密码表不作为日常运营方案。
允许在自己随机库/合成账号/仅localhost的新Coder/IdP内实测和创建无Kubernetes资源的合成模板。
不能再将“没有现成模板”当需要用户输入的阻塞；如遇失败，交准确命令/版本/错误并继续其他步骤。

root、集群写含server dry-run、真实Secret/密码/hash/备份读取写入、现有Keycloak、宿主socket、
NFS/配额/挂载、DNS/TLS/Caddy和镜像导入/推送继续留联合验收。4190和旧平台不替换。
报告分别`docs/reports/W1-R6C.md`、`W2-R6C.md`及更新的`W2-AUTH5-EVALUATION.md`。
