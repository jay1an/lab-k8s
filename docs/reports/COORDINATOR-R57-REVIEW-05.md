# R57 第五轮验收 · 2026-12-22

中央 e8d8504d 加 W1 45f80b1d..1e9e168b，产品提交 f8bce0d2。临时组合验收。W1 未合流，正式单账号未启用，无生产写入。

7 项 Python、32 项 Terraform 模拟测试（含中央补充用例）、CPU/T4 渲染通过。隔离 PG16、W2 作业、W3 HTTP 上传和逐端下载、W1 真实 helper 加有状态工具替身。两个节点使用各自配置，缓存从实际 OCI 读取摘要。未在真实节点导入或运行镜像，未验证远程调度、真实 CUDA 或 Coder。

重放时从临时组合树 services/lab-policy 执行。C 指向中央绝对路径，LAB_POLICY_TEST_DSN 只指向一次性 PG16，Go 使用本地工具链。

    for c in all cpu two cold wrong-target wrong-cri tree config-id default-ns wrong-id; do
      QA_CASE=$c python3 -B "$C/scripts/review/r57/joint05.py"
    done

原六例通过，错误目标、错误 CRI 引用被拒，正确路径到达 ready 并执行撤权。wrong-id 负例也通过，合计 7 项通过。以下三项正例失败。

1. tree 在审核前失败。四台节点只读查询均为 containerd 2.3.6。[inspect](https://github.com/containerd/containerd/blob/v2.3.6/cmd/ctr/commands/images/inspect.go#L52-L59) 调用[树形输出](https://github.com/containerd/containerd/blob/v2.3.6/pkg/display/manifest_printer.go#L94-L115)，首行是引用，不能 json.loads。--content 也保留树形。可按 [images list](https://github.com/containerd/containerd/blob/v2.3.6/cmd/ctr/commands/images/images.go#L93-L129) 的 REF、TYPE、DIGEST 三列精确核验目标。joint05 已提供 list 和 ls 替身。
2. config-id 已通过审核，准备失败。容器运行时的 [image.ID](https://github.com/containerd/containerd/blob/v2.3.6/internal/cri/store/image/image.go#L150-L167) 取配置摘要，[ImageStatus](https://github.com/containerd/containerd/blob/v2.3.6/internal/cri/server/images/image_status.go#L58-L66) 将其写入 id。repoDigests 才应包含完整仓库名和 manifest 摘要。oci.py 已验证配置内容，可以直接传递其摘要。
3. default-ns 在审核前失败。_probe 校验缺省使用 lab-r57-probe，_ensure_ref 和 _ctr 实际缺省使用 k8s.io。测试的 run 替身拒绝进入生产命名空间。

补充审查发现 cli.py 仍可通过 LAB_R57_JOB_DIR 和 LAB_R57_PROBE_RESULT 选择 FileJobClient 和 FakeExecutor。未认定学生能控制服务端环境。需按前轮要求隔离测试入口。真实导入及双节点试点留待以上问题修复后进行。
