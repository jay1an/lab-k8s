# 在 Mac 上打开候选门户

服务器侧已完成 A1 部署，入口是 **https://coder-candidate.lab.internal/lab/**。Mac 需要信任本次候选 CA，并解析两个内网域名。以下操作在 Mac 进行，不在服务器终端进行。

## 1. 信任公开 CA

将服务器上的公开证书保存到 Mac：

`/home/jay1an/coder/development/target/prepare-a1-68d115ec/candidate-ca.crt`

可以在 Codex 文件链接中打开并保存，或通过已有的 SSH/SFTP 连接取回此文件。它是公开证书，不需要下载任何 `.key` 文件。

在 Mac 用聚焦搜索打开“钥匙串访问”，选择“登录”钥匙串，将证书拖进去；双击 **Lab Candidate Root CA 2026**，展开“信任”，将“安全套接字层（SSL）”设置为“始终信任”，保存。若系统要求验证，输入的是 Mac 本机密码。

Apple 官方说明：[添加证书](https://support.apple.com/zh-cn/guide/keychain-access/kyca2431/mac)、[更改证书信任](https://support.apple.com/en-ca/guide/keychain-access/kyca11871/mac)。不删除旧实验室 CA，也不需要导入候选 CA 的签发私钥。

### 已导入但仍然“不受信任”

当前浏览器实测仍报 ERR_CERT_AUTHORITY_INVALID，而服务端链/域名校验正常。把正确的公开根文件保存为 `~/Downloads/candidate-ca.crt`，在 **Mac终端**明确加入系统受信任根：

```sh
sudo security add-trusted-cert -d -r trustRoot -k /Library/Keychains/System.keychain ~/Downloads/candidate-ca.crt
```

按系统提示完成Mac本机验证，然后完全退出并重新打开浏览器。信任的是 **Lab Candidate Root CA 2026**，不是 coder-candidate 的叶证书。[macOS命令示例](https://docs.docker.com/desktop/troubleshoot-and-support/faqs/macfaqs/#add-custom-ca-certificates-server-side)。

## 2. 添加两个域名

在 Mac 终端打开 hosts：

```sh
sudo nano /etc/hosts
```

保留原内容，追加下面一行；若已经有这两个候选名称，先核对现有行，避免重复/冲突：

```text
10.0.0.179 coder-candidate.lab.internal idp-candidate.lab.internal
```

按 Control+O、Return 保存，Control+X 退出，然后退出并重新打开浏览器。使用的网络必须能访问实验室 `10.0.0.179:443`。

## 3. 登录

打开 **https://coder-candidate.lab.internal/lab/**，点击登录进入中文身份服务。只用本轮账号：

- 普通成员：`r8-member`
- Lab 管理员：`r8-admin`

五位密码只存于服务器私有文件：

`/home/jay1an/coder/development/target/prepare-a1-68d115ec/private/browser-accounts.json`

该文件只包含两个测试账号，不含维护 owner、服务 token 或 IdP 管理密码。门户不收集密码，身份服务完成 OIDC 认证后回到门户；不使用 Coder Email/GitHub 登录。

本阶段可以看身份、权限和真实集群资源，不能创建计算工作区；Home/额度/准入尚待下一阶段。逐卡显存与利用率还未接入新遥测，不能从未知值推断空闲。

配置完成后告知统筹，继续真实 Mac 浏览器登录/刷新/隔离/退出和页面联合验收。此前 19 项真实 HTTPS 协议测试不是浏览器视觉验收。
