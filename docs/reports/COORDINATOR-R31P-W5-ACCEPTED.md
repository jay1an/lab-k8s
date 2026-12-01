# R31P：W5配额验收通过，统一更新准备

2026-12-02，新加坡时间。W5报告与专用QA已读取并保留原内容；统筹实跑w5-r31p-quota-check.py通过，真实producer snapshot的owner批准与Home容量、原本项三个PublicClaims目标通过。产品冻结仍c7608b54083355224d88ea1ce55d753dcd06d33c，无本轮产品差异。

W5报告B行102Gi的字节数写错：正确为109521666048，不是108716359680；真实runner断言和W3目标均使用正确值并通过，属报告笔误，不返工产品或重开worker。

新包准备于target/prepare-control-r31q，旧R31M包HOLD保留。构建器接受点更新为c7608b5，新镜像包含bulk批准及Quota投影；部署计划还需给Policy设置仅A/B的LAB_PUBLIC_VOLUME_CLAIMS，否则默认空不会让实际配额增加。发布顺序Policy→Runtime→Portal，Home/数据/数据库/observer/网关不改，NAS PV/PVC和新模板在服务就绪及实际Quota收敛后再接入。

用户已明确GitHub保存规则：小轮仅本地提交，大的整轮功能调通并验收后再推远端工作分支；main按仓库约定通过PR，不因小轮文档/测试或每次ok推送。无需每轮重复询问上传；本轮尚未完成现场联合验证，暂不推送。已只读确认origin为jay1an/lab-k8s，远端main仍b5d76d1；这不等于已验证写入权限。

当前只读现场3节点Ready、20PVC、0运行用户工作区，Policy旧配置尚无公共批准字段，控制服务保持原版本。全worker本项完成；统筹准备制品/具体操作，节点root仍由用户终端执行，不向用户索取密码。
