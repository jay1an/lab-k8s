# R13F 门户刷新修复已上线

2026-11-17，新加坡时间。源码 W4 9822f72，中央 15e3ccd；正式构建 source ref 63953dc。

只新增 `lab-portal-candidate/lab-portal-static-r13f-63953dc` ConfigMap，并对现有 Portal Deployment 的 `portal-site` projected volume 第一来源及版本注解做增量替换。原镜像、Nginx、单文件 `lab-portal-identity`、网关、OIDC 和所有数据保持。没有 root/镜像导入。

真实 HTTPS 浏览器 9 项通过（生产资源/真实管理员/刷新保留表单/预算保持/Home轮询及真实处理中/四卡fresh/无JS错误/完整退出），类型和 8 项目标测试、生产构建通过。五应用 1/1、采集 2/2。

实际操作文件 `target/review-r13f/portal-static.json`、`portal-patch.json`、`portal-before.json`、`portal-executed.json`，浏览器及健康证据同目录。静态站点仅3文件：index.html、index-DGf-SRpV.js、index-dpnSU6BP.css；没有 sourcemap/凭据。

仅撤本次 Portal 更新、保留数据与 ConfigMap：

```sh
kubectl -n lab-portal-candidate patch deployment lab-portal-candidate \
  --type=strategic --patch-file /home/jay1an/coder/development/docs/coordination/executed/R13F/portal-rollback.json
kubectl -n lab-portal-candidate rollout status deployment/lab-portal-candidate --timeout=45s
```

上面是回退说明，不是要求执行。只恢复原 `portal-site` 来源和对应版本注解；Coder 返回链接/隐藏 AI 的 R12W4 gateway 路由独立保持。Home 仍配置中，未安装存储执行器、未创建模板/工作区、未启用 Runtime/准入，不将界面轮询通过写成存储就绪。
