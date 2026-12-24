---
name: ffmpeg-postprocess
description: 用 ffmpeg/ffprobe 对任意来源的视频/音频文件做后处理：合并分离的音视频轨为 mp4、remux、截取片段、抽音频、重编码/转码、烧录或内嵌字幕、截图与校验。用户要求合并 video/audio、剪切片、转 mp4、烧字幕或处理本地媒体文件时使用。
metadata:
  version: 1.0.0
---

# 媒体后处理（ffmpeg / ffprobe）

用 `ffmpeg` 对任意来源的音视频文件做处理（录屏、相机拍摄、下载分轨、其他工具导出的文件等均可）。**下载由对应下载 skill 负责**（例如 `youtube-download` 只产分离的视频轨/音频轨）；本 skill 负责合并、裁剪、转码、字幕烧录与校验。

## 依赖

```bash
ffmpeg -version | head -n 1
ffprobe -version | head -n 1
```

没有 ffmpeg 时先安装（如 Windows 可用 winget/choco 或下载静态包并把目录加入 PATH）。

## 1) 合并视频轨 + 音频轨（最常见：YouTube 1080p DASH）

```bash
ffmpeg -y -i video.mp4 -i audio.m4a \
  -map 0:v:0 -map 1:a:0 -c copy -shortest output.mp4
```

- `-c copy` 只封装不重编码，快且无损；若容器/编码不兼容（如音频为 webm/opus 而目标是纯 mp4）再转音频：`-c:v copy -c:a aac -b:a 192k`。
- 用 `ffprobe` 校验结果（是否带音频、分辨率、时长）：
  ```bash
  ffprobe -v error -show_entries format=duration -of csv=p=0 output.mp4
  ffprobe -v error -show_entries stream=codec_type,codec_name,width,height -of csv=p=0 output.mp4
  ```

## 2) 精确截取片段（字幕时间轴从 0 开始）

```bash
# 精确切（重编码，推荐用于切片后烧字幕）
ffmpeg -y -ss <start_seconds> -i input.mp4 -t <duration_seconds> \
  -c:v libx264 -preset veryfast -crf 20 -c:a aac -b:a 192k -movflags +faststart out.mp4

# 快速无损切（关键帧对齐，可能不准）
ffmpeg -y -ss <start_seconds> -i input.mp4 -t <duration_seconds> -c copy out.mp4
```

## 3) 烧录双语字幕（mp4 → mp4）

```bash
ffmpeg -y -ss <start> -i input.mp4 -t <duration> \
  -vf "subtitles=subtitle.srt:force_style='FontName=Microsoft YaHei,FontSize=18,Outline=2,Shadow=0,MarginV=40,Alignment=2,PrimaryColor=&H00FFFFFF,OutlineColour=&H00000000'" \
  -c:v libx264 -preset veryfast -crf 20 -c:a aac -b:a 192k -movflags +faststart out.mp4
```

- 字幕路径含空格/中文/盘符冒号时，先切到字幕所在目录并用相对文件名，避免 filter 路径转义问题。
- 字幕过长时按 `<日期>_<序号>_...` 等约定命名，字幕与视频时长保持一致。

## 4) 其它常用处理

```bash
# 抽音频
ffmpeg -y -i input.mp4 -vn -c:a copy audio.m4a

# 转码为兼容性更好的 H.264 + AAC mp4
ffmpeg -y -i input.mkv -c:v libx264 -preset veryfast -crf 20 -c:a aac -b:a 192k -movflags +faststart out.mp4

# 截帧检查画面/字幕
ffmpeg -y -ss <seconds> -i input.mp4 -frames:v 1 frame.png

# 拼接同编码片段
printf "file '%s'\n" part1.mp4 part2.mp4 > list.txt
ffmpeg -y -f concat -safe 0 -i list.txt -c copy joined.mp4
```

## 注意

- 操作前确认输入文件路径；输出文件不要覆盖源文件，除非用户确认。
- 处理完用 `ffprobe` 验证时长、流、分辨率；失败如实说明 stderr 关键信息。
