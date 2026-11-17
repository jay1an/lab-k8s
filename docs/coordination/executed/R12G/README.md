# R12G：修正采集镜像，等待节点更新

W1 `5f77761` 已合为中央 `4959800`。相关 Go 测试通过；修正 binary 使用真实集群 API 做了一次创建、两次更新，三次 resourceVersion/observedAt 连续前进。SMI 输入明确是合成数据，临时 ConfigMap 仅在 `lab-gpu-telemetry`，没有改生产样本；测试对象已删除，临时进程已回收。证据 `target/review-r12g/real-api-publisher.json`。

新镜像已构建导出，引用：

`localhost/lab-gpu-collector@sha256:78c2fe00a869a6ce5d3b579ca7b6471a08ab0aefebd6e8908253acfb87869460`

源清单的 reader/writer env、Role/RoleBinding 已统一 `lab-resources`，utility 注入也已明确；候选现网此前已有正确覆盖层，无需重放整个 Resources 部署。

## 当前状态

**尚未在计算节点更新新镜像，采集 DaemonSet 仍 hold、0 Pod。** `gpu-collector.desired.yaml` 是修正版目标配置，`resume-collector.pending.patch.json` 尚未执行。不要直接解除 hold，也不要重新导入旧 R12F 镜像。

用户在 Mac 终端执行下列步骤（sudo 密码只在终端输入）：

```bash
gpu_bundle=/home/jay1an/coder/development/target/review-r12g
for gpu_node in 10.0.0.213 10.0.0.110; do
  scp -3 \
    "jay1an@10.0.0.179:$gpu_bundle/r12g-import-gpu-image.py" \
    "jay1an@10.0.0.179:$gpu_bundle/lab-gpu-collector-r12g.oci.tar" \
    "jay1an@$gpu_node:/home/jay1an/" || break
  ssh -t "jay1an@$gpu_node" \
    'sudo python3 /home/jay1an/r12g-import-gpu-image.py --execute' || break
done
```

两个文件均已在中央上述路径准备好。`import-gpu-image.py` 为同内容工具源，已对实际新 OCI 索引做预检；只允许两台计算节点，只导入镜像，不创建集群对象。

用户完成后由统筹核对两个 Node 实际缓存中的新引用，执行待恢复 patch：先确认旧 image/hold，再原子换 image 并显式移除 hold。不重建 Namespace/SA/RBAC，不清空已有样本。随后核对两节点真实连续更新、四卡型号/显存/利用率、零 GPU 申请、容器资源指标和实际门户 freshness。

若恢复失败，只重新添加同一 hold 以暂停这两个采集 Pod，不删样本/其它数据。W4 导航本轮还没有新报告，仍待交付；门户此前上线版本保持。
