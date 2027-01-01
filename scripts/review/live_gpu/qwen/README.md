# Qwen 真机验收

[实测结论与选卡建议](../../../../docs/reports/COORDINATOR-R283-REVIEW.md) · [普通训练验收](../../README.md#真机训练验收)

这里只测试已经认证的两台双 T4 节点。每次 `start` 会为专用验收账号调整 CPU 和内存，通过门户申请一次最长 5 分钟的整卡训练。每卡配 1 核和 6 GiB 系统内存。单卡、双卡用管理员接口批准，四卡走管理员页面。三种配置都通过学生页面选项目、选独立只读目录、核对命令并提交。结束后清退训练资源、还原额度、核对模拟账单、读取网盘结果。已有师生资料和原工作区不参与。

## 先复核已有数据

本地检查无需显卡。第二条需要控制机上保留的本轮回执、`prepared/pairs.json` 和下载的结果文件，只读本地数据。`two=2` 指同机双卡固定小批量用第二次成功记录。新的验收序列如果全部一次成功就省略这个参数。

```bash
Q=scripts/review/live_gpu/qwen
python3 -IBu -m unittest discover -s "$Q"
python3 -IBu "$Q/verify_series.py" --sequence 1 --attempt two=2
```

[统计代码](analysis.py)按所有进程中最慢的计时窗口计算全局吞吐。独立核对两个计时窗口的样本顺序、输入 token 数、分配卡数、每台唯一采样进程、LoRA 张量形状与摘要。比较续训时还要核对优化器、学习率、梯度缩放、各进程随机数状态和完整损失序列。结果回读只解析 JSON、safetensors 头和原始张量字节。

## 从门户历史任务续训

R284 只需在一个新序列跑三次双机四卡任务。使用下文相同的离线输入、专用验收身份和互斥锁。若轮询捕获排队状态，结束后还会核对提交起算的截止时间、原授权有效期和派发时间。排队太短未采到时不人为延迟派发，也不将其计作现场等待验收。以下用尚未占用的序列号举例。先核对本机对应回执目录，勿重用已结束序列的编号。

```bash
set -e
Q=scripts/review/live_gpu/qwen
seq=3
trial_qwen() { python3 -IBu "$Q/run.py" "$@" --sequence "$seq"; }
trial_qwen stage
trial_qwen prepare four
trial_qwen start four
trial_qwen prepare interrupt
trial_qwen start interrupt
trial_qwen link interrupt
trial_qwen prepare resume
trial_qwen start resume
trial_qwen verify interrupt
trial_qwen audit
python3 -IBu "$Q/verify_series.py" --sequence "$seq"
trial_qwen cleanup
trial_qwen removed
```

`link interrupt` 将历史任务、已读回的断点摘要和原代码清单写入本地回执。它与旧的 `handoff` 互斥，不在 `/input` 里放第二份断点。用同一个新授权，先从历史列表提交不存在的文件，核对 CPU 阶段拒绝且授权未消耗，再选择自动查找。每个进程都要求断点只读且参数与环境变量一致。最后依次验证原文件、96 步损失、最终状态、独立积分记录和临时副本清退。现场已完成的序列可用 `--sequence 2` 离线复算。

## 新一轮的离线输入

01 的 `target/r283` 通过目录链接复用独立数据盘 `/data/lab-assets/.lab-review-qwen` 的已核验输入。保留该缓存，避免重复下载。控制机使用 CPython 3.12，准备脚本依赖 DuckDB 1.4.3 和 tokenizers 0.22.1。训练镜像使用 CPython 3.13、PyTorch 2.7.1+cu128。优先使用本地缓存。按[输入清单](prepare.py)准备下列文件，校验失败时停下核对版本。

- `target/r283/assets` 放 [Qwen 固定版本](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct/tree/7ae557604adf67be50417f59c2c2f167def9a775) 的 `MODEL_FILES` 五个文件，包括许可证和 safetensors 权重。程序不执行模型仓库代码。
- `target/r283/wheels` 放 [锁定清单](wheels.json) 的 wheel 文件，保留原名和摘要。使用 Linux x86_64 的普通 CPython 3.13 版本。依赖只在每台训练机的临时目录安装一次，禁用网络和依赖解析。
- [AFQMC 固定版本](https://huggingface.co/datasets/C-MTEB/AFQMC/tree/b44c3b011063adb25877c13823db83bb193913c4) 使用 `data/train-*.parquet` 和 `data/validation-*.parquet` 各一份。准备时排除超长样本和跨集合重复问句对，交换顺序也视为重复。每个回答只占一个 token。

```bash
Q=scripts/review/live_gpu/qwen
umask 077
python3 -IBu "$Q/prepare.py" target/r283 /data/lab-assets/datasets/huggingface/C-MTEB/AFQMC
```

## 使用一个新序列

选择空闲时段，从仓库根目录运行。`N` 对应未用过的 `target/live-gpu/qwen-suite-N.json`。不要拿另一个序列的检查点或文件替换现有目录。`stage` 和每次新的 `start` 会只读核对全平台未结束的训练。若有人等待或正在运行，请改在空闲时段验收。下面各段按需单独执行，每一例都要先 `prepare` 再 `start`。要复算完整对照，需依次跑完表中 10 个不同用例，`four` 只需执行一次。

```bash
Q=scripts/review/live_gpu/qwen
N=4
python3 -IBu "$Q/run.py" stage --sequence "$N"
python3 -IBu "$Q/run.py" prepare four --sequence "$N"
python3 -IBu "$Q/run.py" start four --sequence "$N"
```

| 用例 | 卡数 | 每卡每次前向的样本数 | 每次更新总样本 | 更新次数 |
| --- | --- | --- | --- | --- |
| `one`、`two`、`four` | 1、2、4 | 8 | 32 | 96 |
| `onebatch`、`twobatch`，共用 `four` | 1、2、4 | 32、16、8 | 32 | 96 |
| `bulkone`、`bulktwo`、`bulkfour` | 1、2、4 | 32 | 128 | 64 |
| `interrupt`、`resume` | 各 4 | 8 | 32 | 前 48 步、后 48 步 |

小批量固定使用原来 3,072 条样本的顺序，便于和连续训练比较。大批量将 4,096 条样本按轮次分别打乱后训练两轮。同一组不同卡数划分到同一次参数更新的样本完全相同。`bulk` 用例和小批量用例的优化过程不同，不跨组比较模型质量。

`interrupt` 等完整检查点提交后向门户取消正在运行的任务。下一步用下面的命令把检查点按摘要复制到本轮的只读输入源，再启动新的 `resume` 任务。保持 `four`、`interrupt` 和 `resume` 三次训练的脚本、模型和环境一致。

```bash
python3 -IBu "$Q/run.py" handoff interrupt --sequence "$N"
python3 -IBu "$Q/run.py" prepare resume --sequence "$N"
python3 -IBu "$Q/run.py" start resume --sequence "$N"
```

## 中断处理与收尾

- 控制机命令中断先检查任务与回执。使用 `continue 用例名` 跟进同一份申请，`verify 用例名` 复查已结束任务。`restore 用例名` 只在本轮临时 CPU、内存额度仍在且修订号一致时使用。不要删除本地回执重试。
- 需要独立重跑时，在该用例的所有命令上指定同一个新 `--attempt N`。如果有脚本错误，先在门户检查该任务的日志、结果目录和退出原因。`ack-empty 用例名` 要求显式指定 `--reviewed-log-sha256`，其值为已检查的 `log_tail` 字符串的 UTF-8 SHA-256。仅接受脚本出错并且输出目录为空的情况。异常产物应保留调查。
- `audit` 读取审批、任务、模拟账单和本地结果，补齐本地卡秒回执。完整序列复算成功后再清理。`cleanup` 创建一个临时普通 CPU 工作区，逐项核对本次项目、实验盘输入、训练副本和输出文件。遇到未知文件或摘要不符则保留。清理后删除临时工作区并从网盘复查。`removed` 只核对退出结果。保留专用回执、审批、历史训练记录与账单。

```bash
python3 -IBu "$Q/run.py" audit --sequence "$N" &&
python3 -IBu "$Q/verify_series.py" --sequence "$N" &&
python3 -IBu "$Q/run.py" cleanup --sequence "$N" &&
python3 -IBu "$Q/run.py" removed --sequence "$N"
```
