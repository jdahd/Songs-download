# 汽水音乐下载器

从汽水音乐下载无损/高品质音频，支持 VIP 付费歌曲。

纯 Python 实现，零第三方依赖（标准库 + ffmpeg），本地 AES-CTR 解密。

## 功能

- 粘贴分享链接即下载，自动解析 track_id
- VIP 付费歌曲下载（需配置 sessionid）
- 自动选择最高码率（最高 1700kbps FLAC 源）
- CENC AES-CTR 本地解密，自动识别 FLAC/AAC 编码
- 解密后自动转 MP3（ffmpeg），附带专辑封面
- 批量下载、文件列表下载
- 三级降级策略：PC API → 网页解析 → 第三方 API

## 安装

```bash
# 依赖
brew install ffmpeg           # macOS
pip install pycryptodome      # AES 解密（或 cryptography）

# 克隆
git clone https://github.com/jdahd/Songs-download.git
cd Songs-download

# 可选：设置 alias
echo 'alias qs="python3 $(pwd)/download.py"' >> ~/.zshrc
source ~/.zshrc
```

## 使用

```bash
# 下载单首（粘贴汽水音乐分享链接）
python3 download.py "https://qishui.douyin.com/s/xxxxx/"

# 下载多首
python3 download.py "链接1" "链接2" "链接3"

# 从文件批量下载（每行一个链接）
python3 download.py --file links.txt

# 强制使用第三方 API
python3 download.py --api "链接"
```

输出目录：`~/Downloads/Music/`

同名文件自动跳过，不会重复下载。

## VIP 配置

免费歌曲无需配置，直接下载。付费歌曲需要 VIP 账号的 sessionid。

### 获取 sessionid

需要 Windows 电脑 + 汽水音乐 PC 客户端 + Fiddler：

1. 安装 [汽水音乐 PC 客户端](https://qishui.douyin.com)
2. 安装 [Fiddler Classic](https://www.telerik.com/fiddler)（免费）
3. Fiddler → Tools → Options → HTTPS → 勾选 **Decrypt HTTPS traffic** → 安装证书
4. 打开汽水音乐，登录 VIP 账号，播放任意歌曲
5. Fiddler 左侧找 `api.qishui.com` 的请求 → 右侧 Inspectors → Headers
6. 在 Cookie 行找到 `sessionid=xxxxxxxx`，复制值

### 配置

```bash
# 方式1：交互式
python3 download.py --login
# 粘贴 sessionid

# 方式2：直接写文件
echo -n "你的sessionid" > .sessionid
```

配置后终端会显示 `VIP模式`。

### 清除

```bash
python3 download.py --logout
```

## 技术原理

```
分享链接 → 302重定向 → 提取 track_id
    ↓
PC API (api.qishui.com/luna/pc/track_v2)
    ↓ sessionid Cookie 认证
加密音频 URL + spade_a 密钥串 + 元数据
    ↓
下载加密 MP4 文件
    ↓
SpadeDecryptor: spade_a → base64解码 → XOR → bitcount → AES hex key
    ↓
AudioDecryptor:
  1. 解析 MP4 box 结构 (moov/trak/stbl)
  2. 从 senc box 提取每个 sample 的 IV
  3. 从 stsz box 提取每个 sample 的大小
  4. AES-CTR 逐 sample 解密 mdat 区域
  5. 修复 codec tag: enca → fLaC (FLAC源) / mp4a (AAC源)
    ↓
ffmpeg 转 MP3 + 嵌入封面
```

## 文件说明

| 文件 | 说明 |
|------|------|
| `download.py` | 下载器主程序 |
| `CLAUDE.md` | AI 助手工作流指令 |
| `how-it-works.html` | 解密原理可视化文档 |
| `.sessionid` | VIP 认证凭证（gitignore，不会上传） |
| `.cookie` | 网页 Cookie 备用（gitignore，不会上传） |

## 注意事项

- sessionid 有效期有限，过期后需重新获取
- 部分歌曲可能因版权限制无法下载
- 仅供个人学习使用，请支持正版音乐
