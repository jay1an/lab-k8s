# R13验收：代码已合流，现场链仍未通过

2026-11-17，新加坡时间。合流：W1 a5abd5e→264fc9a，W3 c9a8841→e6abba7，W4 740db3c/eb0cba2→7f2b902/2a6170d。**仅合流用于验收，本轮尚未部署。**

## 已通过

- Storage模块40项通过，既有runner/outbox/租约/幂等逻辑可复用，新增namespace/PVC只读预检通过。
- 前端类型检查及刷新/Home/资源相关4文件15项通过，额度已设但Home未建、未知标签等文案方向正确。
- Linux平台锁记录与缓存复用成立，无需重新下载依赖和工作区镜像。

## W4：真实App仍会卸载表单

新增功能回归 `src/tests/coordinator-r13-review.test.tsx`，在真正的App+Provider+管理员成员表单中输入未保存原因，然后触发refresh并延迟第二次/me响应。**失败：输入节点变成null。** Provider监听事件后setNonce，原effect无条件setLoading(true)，AppRoutes的loading分支卸载整个路由。

原refresh测试只包useAsync，不包含AppRoutes；原polling测试Probe也不读loading，所以没覆盖该问题。需保留回归并补背景刷新/请求竞态，而不是调整断言避开真实App。日志 `target/review-r13-acceptance/background-refresh-test.log`。

## W3：CPU与部署入口的实际阻塞

1. 两份profile都设gpu_model=Tesla-T4；实际模板gpu_count默认表达式得到 **1**，不是声明的0。Terraform console对两份实际var-file都已复现；2CPU/4GiB也只是文档里的成员输入，没有可执行创建入口落实。
2. 两个ResourceQuota都设persistentvolumeclaims=0，Home PVC会被配额阻止；初始零计算额度不能等于禁止创建Home。
3. 模板的datasets/models卷和挂载仍无条件存在，profile没实现“不挂公共卷”。只建Home仍会缺两个PVC。还需要当前模板要求的 `coder-ca` ConfigMap。
4. template-import.sh带完整合成输入时默认只echo，--apply明确exit1，没有执行导入/成员限制/版本登记代码。CLI示例login --url也不是该版本的实际用法。它尚不是能在联合窗口运行的入口。
5. 联合步骤先创建工作区、最后才从零额度激活，顺序不成立。应由Runtime按Policy有效授权投影，在创建前实际核对允许CPU Pod；不能直接把DB预算复制为授权。

证据 `target/review-r13-acceptance/static-findings.json`、`import-entry-probe.json`。精确token/org由统筹执行时提供，但不能因此省略可执行逻辑；模板ACL是模板资源的权限，不能仅写“版本对两用户可见”而无实际API证明。

## W1：运行链有代码，但安装/接线仍不具体

R13只新增preflight，现有示例不是本候选可执行包：`/etc/lab-storage`、`/var/lib/lab-storage` 等尚不存在；示例runner是未接入的lab-api域名。当前内部服务实际为 lab-policy-internal:8100/HTTP，runner只允许HTTPS或回环HTTP，不能直接编一个https别名。

原executor unit限制AF_UNIX，但其kubectl子进程必须访问Kube TCP API，按该unit安装会阻断。unit的current路径与报告releases/current也不统一。报告里的 `lab-storagectl preflight --config ...` 参数顺序实测exit2；正确全局配置参数在子命令前。

普通权限已核对 /data 是 /dev/sda1、ext4、prjquota，helper已有编译产物、内部Service存在。脱敏公共输入 `docs/coordination/fixtures/r13-operator-public.json` 可直接使用；未知的旧registry/UID/project仅需给只读root探测，再据此准备安装，不需重写存储系统。

## 下一步

只按R13F给原W1/W3/W4小范围补齐，W2不动、不新增worker，不重做整包SHA/旧矩阵。现场Home/任务/预算/镜像及R12W4门户/采集保持；没有设置假READY或重新seed预算。本轮未请求root执行尚不可运行的计划。
