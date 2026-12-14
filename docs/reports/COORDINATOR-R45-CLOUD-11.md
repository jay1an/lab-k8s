# R45 公共库浏览器与论文归档复审

2026-12-14。中央合流 3794fd33，包括 W1 0b5dd6c7、W2 30643b42 和 W4 0114865f。原定时器 active，五账号旧入口现场复核通过。本轮没有改动线上服务、NAS 文件或工作区。无需重新派发上轮修复。

## 复跑结果

- W1 公共库 21 项单测通过。scripts/review/r45/cloud-library-browser.py 使用隔离 Nextcloud 和 Chromium，PROPFIND 207、上传三步 200、状态 200、发布后目录可见、目标字节匹配。追加 --operator 使用新的私有队列和定向扫描也通过。上一轮 HTTP 100 MiB 证据沿用，本轮仅复跑浏览器问题。
- W2 scripts/review/r45/cloud-paper-web.py 通过。两篇同名的期刊与毕业论文独立提交，只确认其中一篇。移除学生组后旧会话不再显示提交，模拟归档服务取走后再次确认不重复入队。browser_lab_papers.py 和 lab_papers_http_test.py 通过，覆盖 Chromium 提交确认、下载隔离、教师撤权、接收故障、重试和清单。当前交付仅到暂存，现场 research-archive-watch 的输入格式和最终回执未验证。页面仍有内部术语和教师端原始用户标识，正式开放前应处理。
- W4 定向测试 6/6、默认与双开关生产构建通过。默认保留已上线的旧上传说明。门户候选尚未部署，两项新入口均默认关闭。

## 下一步仅启用公共库新入口

控制节点操作。新应用只访问专用队列，沿用现有发布定时器，保留旧入口。安装阶段短暂停止定时器并等待当前批次完成，不重建 Nextcloud。目标页为 /apps/lab_library/datasets 和 /apps/lab_library/models。教师测试账号无上传权。

```bash
cd /home/jay1an/coder/development
sudo /usr/bin/python3 -IB scripts/operations/nextcloud-library-direct.py --apply &&
/usr/bin/python3 -IB scripts/operations/nextcloud-library-verify.py --uploads ready --direct
```

scripts/review/r45/cloud-direct-stage.py 在隔离 Nextcloud 测试实际应用包、配置、启用和撤回通过，主机 systemd 和网关为模拟。现场定时器、PHP 配置及真实登录后的新入口仍须验证。独立账号验证失败不自动撤回。必要时使用 sudo /usr/bin/python3 -IB scripts/operations/nextcloud-library-direct.py --rollback 恢复原发布程序并停用新应用，保留队列和数据。撤回后不要覆盖安装。

后续用验收账号验证新入口发布和工作区读取，盘点并排空旧入口后再切换门户。论文应用保持关闭，另行验证现场归档接收、故障对账及不可变归档完成状态。
