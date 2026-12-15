# 论文按年归档与异常恢复复审

2026-12-15。合入 W2 自 30643b42 至 4d657c99 的两轮增量，包含 f83c16c4、a069a432。未发布到现场。

中央在隔离 Nextcloud 上运行下列命令，全部通过。

```bash
python3 -IB scripts/review/r45/cloud-paper-web.py --recovery
python3 -IB scripts/review/r45/cloud-paper-web.py
python3 -IB deploy/coder-candidate/r45/thesis/lab_papers_http_test.py
```

- 仅按发表年份处理已发表的小论文。跨年同名只交付选中记录，学生隔离、下载、撤权和重复确认通过。
- 清单存在但缺附件、内容损坏、同大小内容不符、附件为链接、年份不符、作者不符、批次 ID 不符均返回 409，状态保持 PENDING。完整批次返回 200、保留原确认人，接收端取走后再次确认未重复投递。
- 以上验证至接收队列。现场 research-archive-watch 每两分钟触发，近期服务结果为 success，不能据此断言能接收新应用的批次。新应用默认使用数据目录下 lab_papers/archive-receive，尚需核对实际接收约定、最终年份组织及完成回执。历史目录继续保持原状。

## 下一步

管理员在控制节点运行下列只读检查。仅输出两个固定脚本的摘要和白名单关键词、定时器状态及固定目录是否存在。不会执行归档程序或读取论文。已用合成输入验证输出过滤，现场脚本由 root 管理，未实际读取。关键词只能辅助判断，不能替代最终归档验收。

```bash
cd /home/jay1an/coder/development
sudo /usr/bin/python3 -IB scripts/operations/nextcloud-paper-inspect.py
```
