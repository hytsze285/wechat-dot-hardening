# WeChat Dot Hardening

适用于 [wechat2dot v2.0.0a4](https://github.com/AndreLYL/wechat2dot/releases/tag/v2.0.0a4) 的三个独立小补丁。用于已在 Linux 上部署的微信 ClawBot ↔ ChatGPT Dot 桥接，不安装 OpenClaw，不要求重新绑定现有账号。

这不是独立机器人，也不是腾讯或 OpenAI 的官方集成。wechat2dot 原生模式依赖非公开房间接口，授权范围也不限于一个对话。上游协议、政策或版本变更都可能影响使用；请先阅读[原生模式说明](https://github.com/AndreLYL/wechat2dot/blob/v2.0.0a4/README.md#账号与隐私)。只在自己控制的微信、ChatGPT 账号和服务器上部署。

## 哪个补丁适合我？

| 补丁 | 适用情况 | 范围 |
|---|---|---|
| `short-filenames` | 同一个文件缩短名字后可以发送，长名导致上传报 HTTP 400 | 只替换上传名，保留扩展名和文件字节，把原名附在消息里。96 个转义字符是本项目的保守触发阈值，不是官方上限 |
| `media-dns-google` | 附件已入队，但下载报网络错误；媒体域名在系统 DNS 下解析失败，而 Google DNS 和 CDN 的 HTTPS 探测可达 | 只切换腾讯媒体 CDN 的解析方式，优先尝试 IPv4；不改 VM DNS、不改文字接口 |
| `ilink-ipv4-first` | 登录/收信接口优先尝试 IPv6 时失败，排查已证实该 VM 的 IPv4 可用 | 只调整 iLink 连接选择，不改服务器的全局 IPv6 网络配置 |

已手工打过相同补丁的现有实例，检查会提示已存在，不会覆盖或重启。如果文本收发已正常，不要为了测试附件同时改所有网络设置。

## 应用与回退

用**原有桥接服务的非 root 用户**操作，并使用**同一个 wechat2dot 环境的 Python**。下例是 uv 工具按默认路径安装时的示例；如果不同，用你的 systemd 服务指向的解释器。

```bash
PY="$HOME/.local/share/uv/tools/wechat2dot/bin/python"
"$PY" patch_bridge.py check short-filenames
"$PY" patch_bridge.py apply short-filenames
systemctl --user restart wechat2dot-native.service
systemctl --user is-active wechat2dot-native.service
```

新发一份原本失败的长名附件，确认收到短名附件和原名说明，并能读到实际内容。重启期间微信可能短暂不回消息，但不需要重启 VM。若 shell 没有连接该用户的 systemd 会话，先使用原本管理该用户服务的终端，不要把服务迁回 root。

只有附件网络故障才需要先比较解析方式：

```bash
"$PY" patch_bridge.py probe-cdn
# 仅在系统 DNS 失败且 Google 路径 HTTPS 可达时执行：
"$PY" patch_bridge.py check media-dns-google
"$PY" patch_bridge.py apply media-dns-google
systemctl --user restart wechat2dot-native.service
```

空请求的 HTTP 状态码只用于判断 HTTPS 是否可达。它没有文件授权信息，不能代替一次真实的微信图片或文件测试。iLink 仅 IPv4 优先补丁应在已有对应 IPv4/IPv6 对照证据时才应用。

回退某一个由本工具安装的补丁：

```bash
"$PY" patch_bridge.py rollback short-filenames
systemctl --user restart wechat2dot-native.service
```

工具只回退自己创建的备份。如果检测到后续手工编辑，会拒绝覆盖。程序升级可能覆盖安装目录中的补丁；不要在不同版本上强行安装。

## 常驻与验收

- 使用独立用户运行桥接。用 `systemctl --user is-enabled wechat2dot-native.service` 检查服务启用状态，用 `loginctl show-user 用户名 -p Linger` 核对是否配置免登录启动。退出最后一个 SSH 会话后，直接在微信测收发。
- 历史实测记录：文字双向、微信入站 JPEG/TXT/PDF、自动短名上传 PDF、Dot 发回 Word 均通过。真实环境测试使用的是各补丁的对应修改；本仓库的安装器在原版源码副本上跑过安装和回退测试，未在用户 VM 上重新部署。
- 进程自动重启通过不代表网络重连或整机开机自启通过，这两项未做端到端验收。
- 不要将聊天记录、测试文件、二维码、设备码、数据库或登录文件提交到仓库。以下测试只使用合成文件名，不接触账号数据。

```bash
python3 -m unittest discover -s tests -v
# 可选：使用本地解压的上游 v2.0.0a4 源码再核对补丁位置
UPSTREAM_WECHAT2DOT_SRC=/path/to/upstream-source python3 -m unittest discover -s tests -v
```

上游及第三方版权见 [LICENSE](LICENSE) 和 [NOTICE.upstream.txt](NOTICE.upstream.txt)。仓库不包含上游发行包或运行时凭据。
