# GPU pool labels, selector and RuntimeClass

This directory makes the verified single-T4 scheduling inputs repeatable.

## Pool labels

`gpu-pool-labels.yaml` is the exact desired label plan for the two verified T4
compute nodes. Apply it only from the operator terminal after review:

```sh
sh cluster/apply_gpu_pool_labels.sh          # check only, prints the command
# operator terminal with kubectl credentials:
sh cluster/apply_gpu_pool_labels.sh --execute
```

Do not label control-plane or unknown nodes. The template uses
`pool_label_key = "lab.example/pool"`, `gpu_pool = "gpu-standard"` and the
Policy-returned `lab.example/gpu-model=Tesla-T4` selector; it does not trust a
member-supplied selector.

## RuntimeClass

The existing `nvidia` RuntimeClass has a scheduling toleration for
`nvidia.com/gpu` (operator Exists), which the strict admission rules reject.
`nvidia-workspace-runtimeclass.yaml` defines the independent
`lab-nvidia-workspace` class with the **same `nvidia` handler** but no
RuntimeClass scheduling tolerations. Apply it before publishing the template:

```sh
kubectl apply -f cluster/nvidia-workspace-runtimeclass.yaml
```

The template sets `gpu_runtime_class = "lab-nvidia-workspace"` and uses it only
for GPU builds; zero-card builds keep `runtimeClassName=null`. The strict
admission consumer accepts this class alongside the legacy `nvidia` handler and
still rejects unknown runtime classes.
