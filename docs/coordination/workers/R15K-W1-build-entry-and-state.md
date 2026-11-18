# 原W1：镜像运行复验已过，只补构建入口与工作区可变状态

沿用原工作树/分支，合中央 `coordination-round15j-chain-review-v1`，不重复下载或重做已过版本检查。统筹已独立读取实际OCI：manifest digest为`sha256:993d131125cc675873b3e0a78244bad9d1dafcc8e26b229a63d2cd162f84edb6`（报告949a…是config/image ID），两UID10000/10001、真正只读根、私有无外网namespace、空可写Home，用实际workspace模板启动方式逐个执行Python/VSCode/Jupyter/Codex/Claude/dsh/venv均通过。实际归档和这部分交付保留，不重建大底座。

1. **构建入口仍有实物不一致**：你的`build.sh`要求`offline/agents/bin/codex`，实际完整闭包可执行文件在`offline/agents/node_modules/.bin/{codex,claude,dsh}`，统筹在你工作树原样执行入口就exit2 `incomplete agents closure`。修好准确闭包检查。不要用`buildah images | head -1`猜本次pull的镜像ID，必须取实际pull返回的已核对ID来tag；输出镜像tag/归档位置与版本记录一致。`smoke.sh`里Claude/dsh的`|| true`也应移除，工具失败必须可见（本轮统筹严格复验确实全过，无需为此重复下载）。保留断网构建和已有缓存，无新下载。
2. 完成原任务遗留的Codex可变状态隔离：同一用户多个工作区共用Home时，不能继续让所有实例默认写同一份可变数据库/锁。在镜像工具wrapper/明确env约定中实现按可信workspace实例稳定分目录、单写/权限保护及配置保存策略；用两个合成workspace ID、同一用户Home的本机并发验证，不调用模型/不放真实密钥。**当前模板覆盖了镜像ENTRYPOINT，不能只改默认entrypoint就声称实际工具调用已隔离**。若需要模板传一个可信workspace ID，先把最小env契约交统筹给W3消费，不跨目录修改模板。
3. 交`W1-R15K.md`，区分已通过只读根与仍待真实NFS跨节点后验。仅当镜像实际内容改变才重新导出；工具原版本不更新，镜像未入Registry/节点。GPU系列/Registry授权方案另留后续，不阻塞此小修。

本任务可与原W3的Runtime修订、W2的GPU契约并行；CPU现有缓存镜像试验不等待此项。worker仍不root/集群/节点导入/NFS/网关写，不新开worker。
