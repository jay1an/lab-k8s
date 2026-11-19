# 原W3：Jupyter关闭返工，只接GPU模板消费者

沿用b7ca32f原分支。0517e41的Jupyter URL/healthcheck与两模式目标、Runtime可信约束已接受；官方Coder真实浏览器由统筹后续做，不再要求你重做代理或新DNS。保留cpu-dev profile，用户验收workspace不操作。

W2 admit JSON已有gpu，`contracts/r15-gpu-admit.example.json`可读；只缺helper把它转成字符串。现在即可按样例实现模板映射/消费者目标测试，最终联调等W2的helper小提交，不等库存泵/CUDA全完。

1. 先约定字符串字段为gpu_type_id、gpu_count、gpu_node_selector_json、gpu_visible_memory_bytes、gpu_nominal_memory_bytes、gpu_whole_card、gpu_mixed_card_node；W2实际小样例命名为准。只消费helper受保护响应，逻辑type_id不直接当硬件label。
2. 把可信selector/count落到实际PodSpec，缺/错/冲突/不可解析、非整卡/混卡/显存缺失明确拒绝；Runtime最终约束与模板保持一致。不要另从用户输入或公共目录拿授权值。
3. 保留CPU和preview/stop/delete兼容，不要求CPU有gpu map；gpu_count>0才校验完整GPU输出，模拟预览不能绕过真实启动gate。
4. 至少用实际helper小进程输出→external数据→Terraform计划→PodSpec→现有Runtime规则测试一个完整正例及缺字段/错selector/计数冲突负例，不只手工构造Constraints测试。无现场部署/真实GPU训练声明。

交 `docs/reports/W3-R15R.md`；不新分支/worker，不改W2目录，不root/kubectl/Secret/private/真实库/Home/NFS/用户workspace/导入/网关。
