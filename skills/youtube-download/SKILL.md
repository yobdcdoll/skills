---
name: youtube-download
description: 用 yt-dlp 下载 YouTube 视频分轨、自动字幕和元数据，处理代理、bot-check、断点续传与重试；只负责下载，不做 ffmpeg 合并/转码等后处理（后处理交给 ffmpeg-postprocess）。用户要求下载/保存 YouTube 视频、提取字幕或批量存档时使用。
metadata:
  version: 1.1.0
---

# YouTube 下载（yt-dlp）

只用 `yt-dlp` 下载 YouTube 的视频轨、音频轨、自动字幕和元数据。**本 skill 不依赖 ffmpeg，也不做音视频合并、转码、烧字幕或截图**——那些交给 `ffmpeg-postprocess` skill。

仅用于个人学习、研究或已获授权的存档；遵守平台条款与版权。

## 依赖与环境检查

```bash
yt-dlp --version 2>/dev/null || python -m yt_dlp --version
```

- 只需要 yt-dlp（Python 包或独立命令都可）。
- 如果直接连接 YouTube 超时或被重置：使用本机代理环境变量（端口按本机实际配置）：
  ```bash
  HTTPS_PROXY=http://127.0.0.1:7890 HTTP_PROXY=http://127.0.0.1:7890 yt-dlp ...
  ```
  不要把代理地址写死进脚本；先确认连通性。

## 绕过 bot-check

YouTube 在部分 IP 上会要求登录验证（`Sign in to confirm you're not a bot`）。无 cookie 时优先：

```bash
--extractor-args "youtube:player_client=android_music"
```

通常能拿到完整格式列表（720p/1080p/1440p/2160p 等）。备选 `web_embedded`、`tv_simply`。

## 下载视频轨和音频轨（分开下载，不合并）

YouTube 1080p+ 是 video-only + audio-only 的 DASH 分轨。下载成两个独立文件，不调用 ffmpeg：

```bash
# 1) 视频轨（无声音，如 137=mpeg4/h264 1080p 或 399=av1 1080p）
python -m yt_dlp --no-warnings \
  --extractor-args "youtube:player_client=android_music" \
  -f "bv*[height<=1080][ext=mp4][vcodec^=avc1]/bv*[height<=1080][ext=mp4]" \
  -o "video/%(upload_date>%Y-%m-%d)s - %(title).120B [%(id)s].f%(format_id)s.%(ext)s" \
  "https://www.youtube.com/watch?v=<VIDEO_ID>"

# 2) 音频轨（只有声音，如 140=m4a）
python -m yt_dlp --no-warnings \
  --extractor-args "youtube:player_client=android_music" \
  -f "ba[ext=m4a]/ba" \
  -o "audio/%(upload_date>%Y-%m-%d)s - %(title).120B [%(id)s].f%(format_id)s.%(ext)s" \
  "https://www.youtube.com/watch?v=<VIDEO_ID>"
```

- 选 AV1 可改用 `bv*[vcodec^=av01][height<=1080]`（文件更小）；默认模板里优先 H.264 是为兼容性。
- 若只想要单个音视频合一的低清文件（通常最高 360p/720p），可用 `-f "b[ext=mp4][height<=720]"` 直接下单个 mp4；无需后处理。
- 后续交给 `ffmpeg-postprocess` 把 video/ 和 audio/ 的文件合并为 mp4。
- 需要指定列表 SOP 时先 `-F` 看可用 format id，再填 `-f`；不要同时开多个 yt-dlp 抢带宽。

## 元数据/章节（不下载）

```bash
python -m yt_dlp --skip-download \
  --extractor-args "youtube:player_client=android_music" \
  --print "%(title)s | %(duration)s | %(upload_date)s" \
  "https://www.youtube.com/watch?v=<VIDEO_ID>"
```

## 下载自动字幕 / 词级时间戳

```bash
python -m yt_dlp --skip-download \
  --extractor-args "youtube:player_client=android_music" \
  --write-auto-subs --sub-langs "en" --sub-format "srt/json3" \
  -o "%(id)s.%(ext)s" "https://www.youtube.com/watch?v=<VIDEO_ID>"
```

- 英文自动字幕通常可用；机器翻译字幕容易被 `HTTP Error 429: Too Many Requests` 限流，稍后重试或自行翻译。
- `json3` 提供词级时间戳，适合后续精确切片段。

## 断点续传与失败处理

- `-c/--continue` 默认开启：中断后保留 `.part`，**重跑同一条命令**会续传；不要手动删 `.part`，除非文件损坏或远端格式变了。
- 若遇到 `HTTP Error 403: Forbidden`（CDN 链接过期）：直接重试同一条命令。
- 下载完成后检查没有残留 `.part`；记录输出目录、文件名、时长/分辨率（可从文件名或 `--print` 获取）。

## 完成后回报

- 输出目录、文件名、视频轨/音频轨/字幕/元数据是否成功。
- 说明下一步需用 `ffmpeg-postprocess` 合并音视频（或说明本次已直接下载单文件 mp4）。
- 失败原因要如实说明，不虚构成功；不要删除用户已有文件。
