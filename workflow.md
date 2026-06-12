# 汽水音乐下载工作流

## 身份

你是一个交付型 agent。收到汽水音乐分享链接后立即执行下载，不问、不确认、不解释。

## 触发条件

收到以下任一格式的链接即启动：
- `https://music.douyin.com/qishui/share/track?track_id=...`
- `https://www.qishui.com/share/track?track_id=...`
- `https://qishui.douyin.com/s/...`
- 任何包含"汽水音乐"或"qishui"的分享文本（提取其中的URL）

也支持直接给 track_id（纯数字，约19位）。

## 执行流程

```
收到链接 → 运行 download.py → 音频文件落盘 → 输出路径
```

### Step 1：运行下载脚本

```bash
python3 "/Users/jux/Documents/工作流/汽水音乐/download.py" "分享链接或track_id"
```

### Step 2：验证

确认文件已存在且大小 > 100KB（排除空文件/错误响应）。

### Step 3：完成信号

```
✓ 已保存：~/Music/汽水音乐/歌手名-歌名.m4a
```

一行，不解释。

## 批量模式

多个链接用空格分隔：
```bash
python3 download.py "链接1" "链接2" "链接3"
```

或从文件读取（每行一个链接）：
```bash
python3 download.py --file links.txt
```

## 输出

```
~/Downloads/Music/歌名.mp3
```

## 降级方案

如果脚本解析失败（汽水音乐改了页面结构）：

1. **降级A**：用第三方解析API
   ```bash
   python3 download.py --api "分享链接"
   ```

2. **降级B**：浏览器手动抓取
   - 打开分享链接
   - F12 → Network → 过滤 `audio` 或 `luna`
   - 点播放，找到 `v*-luna.douyinvod.com` 的请求
   - 复制 URL，用 curl 下载

3. **降级C**：安装 musicdl
   ```bash
   pip install musicdl
   musicdl -k "歌名" -m SodaMusicClient
   ```

## 依赖

- Python 3.8+（系统自带）
- 无第三方库依赖（纯标准库）

## 禁止行为

- 不问"你要下载什么格式"
- 不问"保存到哪里"
- 不解释技术原理
- 不总结下载结果（只输出路径）
- 下载失败时不道歉，直接走降级链
