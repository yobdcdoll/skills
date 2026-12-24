---
name: youtube-download
description: 用 yt-dlp + ffmpeg 下载 YouTube 视频、自动字幕和元数据，支持高清 DASH 音视频合并、断点续传、代理与 bot-check 处理。用户要求下载/保存 YouTube 视频、提取字幕、批量存档或分析视频内容时使用。
metadata:
  version: 1.0.0
---

# YouTube 下载（yt-dlp + ffmpeg）

用 `yt-dlp` 下载 YouTube 视频/字幕，用 `ffmpeg` 合并高清 DASH 的音视频轨。仅用于个人学习、研究或已获授权的存档；遵守平台条款与版权。

## 依赖与环境检查

```bash
yt-dlp --version 2>/dev/null || python -m yt_dlp --version
ffmpeg -version | head -n 1
ffprobe -version | head -n 1
```

- **ffmpeg 是必需项**：YouTube 1080p+ 通常是 video-only + audio-only 两条 DASH 流（如 `137`/`399` + `140`），必须由 ffmpeg 合并成一个 mp4；没有 ffmpeg 时 yt-dlp 会报 `You have requested merging of multiple formats but ffmpeg is not installed`。不要为了绕过依赖去降级到 360p 单文件格式。
- 如果直接连接 YouTube 超时或被重置：使用本机已有的代理，例如在命令前设置
  `HTTPS_PROXY=http://127.0.0.1:7890 HTTP_PROXY=http://127.0.0.1:7890`
  （端口按本机代理软件实际配置调整；不要把代理地址写死进脚本）。先 `curl -I https://www.youtube.com` 或 oEmbed 检查连通性。

## 关键参数与经验

YouTube 在部分 IP 上会要求登录验证（`Sign in to confirm you're not a bot`）。无 cookie 时优先试：

```bash
--extractor-args "youtube:player_client=android_music"
```

它通常能拿到完整格式列表（含 1080p/1440p/2160p）并绕过该提示。其次可试 `web_embedded`、`tv_simply`（可能只返回无格式）。

### 下载单个视频（1080p，英文原声，可续传）

```bash
python -m yt_dlp --no-warnings --newline \
  --extractor-args "youtube:player_client=android_music" \
  -S "lang:en,res:1080,vcodec:h264,acodec:m4a,ext:mp4:m4a" \
  -f "bv*+ba/b" \
  --merge-output-format mp4 --windows-filenames \
  -o "%(upload_date>%Y-%m-%d)s - %(title).120B [%(id)s].%(ext)s" \
  "https://www.youtube.com/watch?v=<VIDEO_ID>"
```

- `-S` 选 1080p H.264 + m4a 原声，兼容性好；要 AV1/VP9 或更高分辨率可去掉 `vcodec:h264` 或调 `res:2160`。
- 多个视频可循环 ID 依次下载；不要同时跑多个 yt-dlp 抢带宽。
- 简写格式：`-f "bv*[height<=1080][ext=mp4]+ba[ext=m4a]/b[height<=1080]"`。

### 下载自动字幕 / 词级时间戳

```bash
python -m yt_dlp --skip-download \
  --extractor-args "youtube:player_client=android_music" \
  --write-auto-subs --sub-langs "en" --sub-format "srt/json3" \
  -o "%(id)s.%(ext)s" "https://www.youtube.com/watch?v=<VIDEO_ID>"
```

- 英文自动字幕通常可用；机器翻译字幕请求容易被 `HTTP Error 429: Too Many Requests` 限流，稍后重试或自行翻译。
- `json3` 提供词级时间戳，适合后续精确切片段。

### 元数据/章节（不下载）

```bash
python -m yt_dlp --skip-download --print "%(title)s | %(duration)s | %(upload_date)s" \
  --extractor-args "youtube:player_client=android_music" "URL"
```

### 断点续传与失败处理

- `-c/--continue` 是默认行为：中断后保留 `.part`（HLS 为 `.part-Frag*`），**重跑同一条命令**会从断点继续；不要手动删除 `.part`，除非文件损坏或远端格式变了。
- 若 `.part` 损坏：删除该 `.part` 再重下。
- 若抓到一半返回 `HTTP Error 403: Forbidden`：通常是 CDN 链接过期，直接重试同一条命令（已下载部分会续传或跳过）。
- 下载完成后检查没有残留 `.part`，并用 `ffprobe` 验证时长/流：
  ```bash
  ffprobe -v error -show_entries format=duration -of csv=p=0 input.mp4
  ffprobe -v error -show_entries stream=codec_type,codec_name,height -of csv=p=0 input.mp4
  ```
- 磁盘空间：1080p 长视频约每小时 0.5–1.5 GB，先确认空间充足。

## 完成后回报

- 输出目录、文件名、时长、分辨率/编码、是否含音频。
- 字幕/元数据文件是否成功（429 或 403 等失败原因要说明，不虚构成功）。
- 如需后续切片/字幕翻译，可交给对应 skill 或工具处理。
