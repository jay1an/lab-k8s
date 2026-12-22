# R57 第四轮验收 · 2026-12-22

W2 已合入 dbfa6914。W1 暂缓，个人镜像未部署，未启用试点账号。无现网变更。

在中央 2923ecca 的临时导出中组合 W1 45f80b1d..db8eb159 和 W2 00edca6e..5a015303，排除已合入的 0030、0032。W2 合流前逐文件比对通过。隔离 PG16 全套 Go 顶层 251 项通过，未见跳过。contract02 和 lease03 通过，重复审批返回 200，漂移集合提交返回 false。合入后在中央重跑 go test ./... -run 'R57|Personal' -count=1，8 项通过。

W1 运行端 7 项、模拟 provider 的 Terraform 32 项通过。用 R54 online.build 两份模板生成候选，CPU 和 T4 的 terraform fmt - 解析均成功，T4 专用环境片段有个人镜像条件。未实际启动 GPU。

## 联调

从临时组合树 services/lab-policy 运行，C 指中央绝对路径，LAB_POLICY_TEST_DSN 只指向一次性 PG16。脚本会生成临时 Go 测试。W3 本地 HTTP、W2 worker 和 W1 helper 共同运行，ctr、crictl 和 Coder 为替身。双节点使用独立配置和本地共享文件系统。未证明跨机传输或实际运行时可见性。

    for c in all cpu two cold wrong-target wrong-cri; do
      QA_CASE=$c python3 -B "$C/scripts/review/r57/joint04.py"
    done

前三项通过，均从 pending 到 ready，摘要及 Jupyter 保留，后续撤权通过。后三项失败。

- cold 模拟空缓存。实际 W3 文件 index.json 的 manifest 无命名注解，helpers.py 的 probe、prepare 都只执行 images import 路径。本机 ctr images import --help 显示默认名称 import-日期且 digests 默认关闭。替身按此规则无法找到指定引用，probe 进入 failed。需现场用可信样本再验证。
- wrong-target 让 ctr inspect 返回错误 target.digest。_prepare 的 walk 结果从未用于断言。
- wrong-cri 让 status.repoDigests 返回另一个引用，仅 annotations.requested 含正确值。当前检查是全文子串匹配。两个反例均得到 expected failed got ready。日志 digest matches true 只比对 Policy 记录与上传摘要。

此外 _probe 直接使用 payload.image_ref，清理的 ctr containers rm --force 在本机帮助中不存在。节点入口接收本地路径，需补跨机独立目录交付证据。下一轮仅 W1。通过后再用可信镜像验证节点空缓存与实际工作区。
