# 原W3：LimitRange缺Namespace，完整检查所有实际请求路径

MicroTime修订已经真实选主/续约成功；两个试点Namespace及ResourceQuota已由controller创建，但未Ready。首个实际失败：

```text
apply limitranges/lab-runtime-limits:
PATCH /api/v1/limitranges/lab-runtime-limits: 404 the server could not find the requested resource
```

`project.UserObjects`调用无user参数的`limitRangeObject()`；该Object.Namespace和Body.metadata.namespace均为空，实际REST路径缺 `/namespaces/coder-u-<owner>`。原fakeKube接受任意PATCH而漏测，不能以fake通过推断API路径有效。

只修原分支中的这处投影；**同时检查所有UserObjects的namespaced资源route/body namespace一致、均来自当前owner**。中央已有 `/home/jay1an/coder/development/services/lab-runtime/internal/project/coordinator_namespace_test.go`，请同步保留功能断言；controller的协议测试须对缺namespace的namespaced写入返回真实404语义，而不是任意PATCH都200。不要只新增测试而不修现有宽松fake的关键路径。

检查Namespace/Quota/LimitRange/RoleBinding/NetworkPolicy两份及default SA补丁的实际URI，避免逐对象等现场报错再改。原容量wire、Lease、owner限制及其他已过功能保持。只本机修改/目标测试，不root/集群写/镜像导入，不手工创建对象或SQL标ready。交 `docs/reports/W3-R14K.md` 和独立提交。

统筹已保存现场日志并暂停Runtime0，保留两个Namespace/Quota/Lease/所有旧数据；后续将先用真实API dry-run验证完整controller请求链，再重建/导入必要的Runtime镜像。W1继续NFS任务，W2/W4不动，不新增worker/旧矩阵/整包SHA。
