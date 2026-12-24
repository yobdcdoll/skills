---
name: publish-douyin
description: 把本地视频发布到抖音创作者中心（创作者平台），使用 agent-browser CLI 的持久登录 profile/session 完成上传、标题与描述填写、发布等待和作品状态检查。用户要求发布/上传视频到抖音、查看抖音作品审核状态时使用。
metadata:
  version: 1.0.0
---

# 抖音视频发布

用全局 `agent-browser` CLI + 持久化登录 profile 发布视频到抖音创作者中心。

## 前置

- `agent-browser` 全局 CLI；没有时安装：`npm i -g agent-browser && agent-browser install`。
- 持久 profile：`~/.agent-browser-profiles/social`（Windows：`%USERPROFILE%\.agent-browser-profiles\social`），会话名 `social`。
- 该 profile 应已登录抖音创作者中心；登录过期时用同一个 profile 的 `--headed` 窗口重新扫码，不要新建 profile、不要复制/导出 cookie、不要打印 cookie 或 token。
- 只操作用户要求的账号与内容；不修改账号设置、不删除作品、不切换账号。
- 不要强杀 `msedge.exe`/Edge；发布前确认视频路径、标题和文案是用户确认过的版本。

## 命令

```bash
PROFILE="$HOME/.agent-browser-profiles/social"
agent-browser --session social --profile "$PROFILE" --headed open <url>
agent-browser --session social get url
agent-browser --session social snapshot -i
agent-browser --session social get text body
agent-browser --session social screenshot <path>
agent-browser --session social close
```

不要同时让两个 agent 共用 `social` 会话。

## 发布流程

1. 打开 `https://creator.douyin.com/creator-micro/content/upload`。
2. 对页面的 `input[type=file]` 设置视频（MP4）路径；上传后页面进入 `/creator-micro/content/post/video?...` 编辑页。
3. 填写 `input[placeholder*='填写作品标题']`（标题）和 `div[contenteditable=true]`（作品描述/正文，可写简介、来源、`#话题`）。
4. 点击“发布”按钮；页面跳到“内容管理”并出现“作品上传中，请勿关闭页面…%”提示。
5. **保持页面/浏览器打开，等上传到 100% 并自动发布完成**（上传中不要 `close`，否则会中断）。
6. 核验：在 `https://creator.douyin.com/creator-micro/content/manage` 看到该标题，初始状态通常为“审核中”，随后变为已发布；“审核中/未通过”筛选下不应有异常项才算正常。

## 发布前检查

- 视频时长/内容与用户要求一致；字幕或文案不含涉台、涉政等敏感表述（如把台湾当作主权实体的说法）。
- 标题按页面计数限制填写，简短明确；不要用超长标题塞满描述。
- 完成后回报：标题、时长、发布时间、上传是否完成、审核状态；异常时说明观察到的提示，不虚构结果。
