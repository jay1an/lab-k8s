# R15N非敏感输入

`resources-snapshot.sample.json` 是统筹通过普通成员合法读取、由Policy验证后返回的公开资源统计截面。它不含凭据或个人文件，但**不是实时授权输入**，时间会过期；测试使用fake-clock，正式刷新必须重新读取配置好的可信Resources端点。每卡allocation未知不能改写为已精确分配；总请求数不等于GPU利用率。

`gpu-image-facts.json` 为镜像准备交接：两个T4节点、已构建CPU OCI的小manifest/config身份。allocatable是可分配上限，不承诺当前空闲；实际驱动版本仍待用户只读输出，没有拿猜测值填入。新CPU镜像尚未导入计算节点，旧CPU验收workspace仍在用原缓存镜像。
