# R21N：真实ctr归档识别修复与续接

2026-11-24，新加坡时间。用户在t4-01启用iscsid、通过目录准备后，首个engine导入失败：`untar manifest "./manifest.json": json: cannot unmarshal object into ... []struct`。for循环已停止，t4-02未开始；尚无node_prepared=true，control NAS步骤未确认。

原因是W1归档包含完整OCI标准成员，同时带下载过程根manifest.json对象；containerd将该文件按Docker archive的manifest数组解析，报错。此前buildah读取通过不能证明ctr兼容，统筹此次补真实目标工具验证。

已修运维导入器：检测OCI后仅流式传递oci-layout/index.json/blobs给ctr stdin，不改原归档、不重传/重下载层；正常Docker归档继续原路径。保匿名init镜像base-name和全名核实，子进程失败/中断均回收。

验证：13项护栏通过；在普通用户自有目录启动独立containerd v2.3.6、私有socket/content store，复现原归档exit1；修订流程实际导入全部14镜像并核对14完整引用成功。使用--no-unpack，仅验证目标格式解析/内容导入和引用，宿主机解包仍由已授权节点步骤完成。独立daemon已terminate/wait，私有root/state已清除，没有连接或修改系统containerd/集群。

证据：`target/review-r21n-containerd/run-853318cc/result.json`。包内host_prepare和OPERATOR已同步。Mac续接循环发现已有包时只更新小脚本；首台不用再复制3GB，第二台首次复制后准备。所有操作仍属用户已批准基础阶段，不再次确认，不删除镜像/旧Home或改账号/数据库。
