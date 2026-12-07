# W3 R39 RELEASE：`lab-gpu-t4` 正式双卡 profile

| 项目 | 值 |
| --- | --- |
| 源码 | `3c53d27` |
| 报告 | 本文件 |
| 基线 | W3 `f543614` / W2 `379d430` |

## 1. 正式 profile

`deploy/candidate-artifacts/r39-gpu-access/profiles/lab-gpu-t4-release.tfvars`：

- slug 保持 `lab-gpu-t4`；
- `0/1/2` 整卡选项，`max_gpu_cards=2`；
- `gpu-standard`、`tesla-t4-16gb`、现有 `lab.local/gpu-dev@sha256:c652...`；
- `lab-nvidia-workspace`、同一节点一个 2 卡 Pod；
- `pilot_owner_only=false`：所有经 Policy 批准的成员可启动；
- 试点白名单 profile `lab-gpu-standard-r39.tfvars` 保留，账号隔离不混入正式 profile；
- CPU/RAM 仍由 Coder 表单按账号额度填写。

正式 GPU 启动在创建 Pod 前必须通过 `terraform_data.lab_policy_gate` 的完整服务端结果
（allow + namespace/home/uid/gid/build/reservation/spec revision），之后
`gpu_binding` 校验类型、数量、整卡、显存和型号 selector；缺字段/拒绝即 fail-closed。

`release/lab-gpu-t4-release.json` 记录环境和回退字段：

- `max_gpu_cards=2`、`gpu_count_options=[0,1,2]`；
- environment key `gpu-t4-pytorch-r33`，镜像 digest；
- environment version UUID、active Coder version、previous active version 待联合窗口
  回填；
- 回退 profile 为 R39 pilot `profiles/lab-gpu-standard-r39.tfvars`，回退到上一个
  Coder 版本。

## 2. 测试

```text
terraform fmt/validate                                  pass
terraform test -filter=tests/lab_gpu_release.tftest.hcl  3 passed
  release_approved_one_card                             pass
  release_approved_two_cards                            pass
  release_cpu_member                                    pass
terraform test -filter=tests/lab_gpu_multi.tftest.hcl    4 passed
  1/2 card, 3-card template guard, normal stop
sh tests/test_release_negatives.sh                       4 rejected
  no-grant / budget / server reject / incomplete admission
python3 tests/test_build_packages.py                     pass
python3 tests/test_build_package.py                      pass
```

负例使用 `command=apply`：外部 helper 的 `allow=false` 在 plan 阶段可能是未知值，必须在
创建 Pod 前实际失败；四个目标均在 `lab_policy_gate`/完整身份检查处拒绝。

## 3. 打包

`build_packages.py` 现在显式写入根 `.` 和每个子目录条目，避免 Coder 解包缺目录；
测试检查三个/五个归档中的顶层生效 profile、目录条目和没有旧 `dist/`。

```text
lab-cpu-small        d20d9e73173f8b3104a140f9ccddde984b5127d48b8f22367e195d15b7ec4d06
lab-gpu-standard     c85b283739ccb5b63673f19d12a309e1471d3ece9238f9964faaca556001aba4
lab-gpu-standard-r39 b6d73308c42f78fa228a2fb6345aaf10754fb2649754259b0e5cf968add666b3
lab-gpu-t4-release   cb85a7b2fec0ef8807c22e5c523381b64b8aed218d415e8d0c926b692dcb8a6f
lab-gpu-premium      6acbf785e53b538c16476aa9beaba016c6a83b8b5ddaa2560f4cf6cb40db8dcc
```

Coder 导入：解包后 `coder templates versions create lab-gpu-t4 --directory <dir> --variable-file <dir>/pilot.tfvars`。旧工作区停止/回收路径在测试中通过非 start 分支；未发布/导入/apply，真实版本 UUID、现场滚动和实卡由统筹执行。
