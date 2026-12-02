# R33L：两台计算节点准备GPU镜像

GPU候选的运行入口和只读根已验，实际OCI固定引用已在独立普通用户containerd中导入/解析成功；不需要重建或重新下载。

准备包：`/home/jay1an/coder/development/target/prepare-gpu-r33l`。仅含一个GPU镜像、导入工具和公开元数据。归档复用已存在的10.79GB OCI硬链接，不复制生成第二份；发送到计算节点时需要正常LAN传输。

在当前控制节点终端执行，逐台输入SSH/sudo密码：

```bash
gpu_bundle=/home/jay1an/coder/development/target/prepare-gpu-r33l
for gpu_node in 192.168.1.210 192.168.1.211; do
  scp -r "$gpu_bundle" "jay1an@$gpu_node:/home/jay1an/" || break
  ssh -t "jay1an@$gpu_node" \
    'sudo python3 /home/jay1an/prepare-gpu-r33l/tools/host_import.py --bundle /home/jay1an/prepare-gpu-r33l --role compute --execute' || break
done
```

每台最后应返回`imported:true,count:1,role:compute,services_updated:false`。工具只操作节点镜像缓存，正常导入时核对固定引用；不会创建/重启Pod、开放GPU额度或改NAS/Home。只接受两台compute主机和linux/amd64、非root工作区镜像配置。

两台都成功后统筹再只读核对缓存，准备独立GPU模板及一张T4的联合试验。实际CUDA运算/卡UUID/停止释放仍未验证。本步不代表GPU工作区已经对用户开放。
