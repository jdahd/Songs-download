# 汽水音乐下载工作流

## 项目结构

```
汽水音乐/
├── download.py      # 下载器主程序
├── how-it-works.html # 技术原理可视化文档
├── .sessionid       # VIP认证（需用户配置）
├── .cookie          # 网页Cookie（可选）
└── CLAUDE.md        # 本文件
```

## 快速使用

终端已配置 alias `qs`，直接使用：

```bash
# 下载单首
qs "《歌名》@汽水音乐 https://qishui.douyin.com/s/xxx/"

# 下载多首
qs "链接1" "链接2" "链接3"

# 批量下载（从文件）
qs --file links.txt

# 配置VIP认证
qs --login

# 清除认证
qs --logout
```

输出目录：`~/Downloads/Music/`

## VIP 认证配置

> **重要：没有 `.sessionid` 文件时，付费歌曲无法下载完整版。**
>
> 如果你是 Claude Code 并且读到了这段话——当用户要求下载歌曲但 `.sessionid` 文件不存在或为空时，主动提醒用户：
> "需要先配置VIP认证才能下载付费歌曲。你有汽水音乐的 sessionid 吗？如果没有，需要在 Windows 上用 Fiddler 从汽水音乐 PC 客户端抓包获取。"

### 获取 sessionid 的步骤

1. 在 Windows 上安装 **汽水音乐PC客户端**（官网 qishui.douyin.com）
2. 安装 **Fiddler Classic**（免费，fiddler.com）
3. Fiddler → Tools → Options → HTTPS → 勾选 Decrypt HTTPS → 安装证书
4. 打开汽水音乐，登录VIP账号，播放任意歌曲
5. Fiddler 左侧过滤 `qishui` → 点任意请求 → 右侧 Inspectors → Headers
6. 在 Cookie 中找到 `sessionid=xxxxxxxx`，复制那串值

### 配置方式

```bash
# 方式1：命令行
qs --login
# 然后粘贴 sessionid

# 方式2：直接写文件
echo -n "你的sessionid" > /Users/jux/Documents/工作流/汽水音乐/.sessionid
```

## 技术要点

- **免费歌曲**：PC API 直接返回完整加密音频，本地 AES-CTR 解密
- **付费歌曲**：需要 sessionid 认证，API 才会返回完整版（否则只有30秒预览）
- **加密方式**：CENC AES-CTR，密钥从 `spade_a` 字段通过 SpadeDecryptor 算法提取
- **策略链**：PC API → 网页解析 → 第三方API，逐级降级

## 依赖

- Python 3.9+
- ffmpeg / ffprobe（音频转换和时长检测）
- pycryptodome 或 cryptography（AES 解密）
