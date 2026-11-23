# R17J 最后验包：按顺序交接

基线：平台 `platform-195acf41`，W1 `f6f9e90`。W3上轮space阶段/路由问题已由W5复验通过，不重做。

## 1. 原 W1 先做

- 修systemd ExecStart写死构建机路径的问题：由实际安装目录生成unit，包复制到不同临时目录也能正确定位入口。安装说明与unit一致，不能要求操作者自行手改遗漏字段。
- 按受控配置核对ReadWritePaths与NAS备份目标、state/export目录以及quota/NFS所需权限，避免预检通过后服务被自身限制挡住；最小权限并明确现场待验证项。
- preflight.json是运行结果，不应令静态完整性清单失效；移出静态清单或正确收尾生成即可，不重跑全树SHA/旧业务矩阵。
- 新包、新ref交 `docs/reports/W1-R17J.md`。只本机临时副本测试，不root/systemd/真实data。

## 2. 原 W3 等 W1 新包后做

只更新冻结主机副本、SOURCES/handoff与准确安装命令，产新平台包，交 `docs/reports/W3-R17J.md`。不重做产品、镜像和已过输入矩阵。

## 3. 原 W5

可先做真实API验证：当前 `stage/proof_registration.py` 是Python自制“Policy-shaped handler”，不是实际Go Policy，不能作为真实接口接线证明。将生成的registration-plan请求交给固定Policy真实handler+自有随机PG，验证身份/角色、两owner配置与实际返回space ID；不改请求凑测试，不seed READY。API所需保护backend/identity可用合成fixture。

等W1/W3新包后，仅复验迁移安装路径、unit/config匹配、静态清单与执行命令；沿用已过负例，不重做旧矩阵。交 `docs/reports/W5-R17J.md`，明确包装通过与现场输入阻断。

无需新worker；W2/W4暂停。全部阶段不root/SSH/kubectl/真实库或Secret/实际data/导入/部署/下载，不执行报告里的安装或删除命令。包通过后统筹再组织只读现场预检。
