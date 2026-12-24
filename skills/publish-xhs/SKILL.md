---
name: publish-xhs
description: 把本地视频发布到小红书创作服务平台（发布视频笔记），使用 agent-browser CLI 的持久登录 profile/session 完成上传、标题与正文填写、发布和笔记状态检查。用户要求发布/上传视频到小红书、查看小红书笔记审核状态时使用。
metadata:
  version: 1.0.0
---

# 小红书视频笔记发布

用全局 `agent-browser` CLI + 持久化登录 profile 发布视频到小红书创作服务平台。

## 前置

- `agent-browser` 全局 CLI；没有时安装：`npm i -g agent-browser && agent-browser install`。
- 持久 profile：`~/.agent-browser-profiles/social`（Windows：`%USERPROFILE%\.agent-browser-profiles\social`），会话名 `social`。
- 该 profile 应已登录小红书创作服务平台；登录过期时用同一个 profile 的 `--headed` 窗口重新扫码，不要新建 profile、不要复制/导出 cookie、不要打印 cookie 或 token。
- 只操作用户要求的账号与内容；不修改账号设置、不删除笔记、不切换账号。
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

1. 打开 `https://creator.xiaohongshu.com/new/note-manager` 或创作首页。
2. 点击“发布视频笔记”/“发布笔记”，进入上传页；页面有接受 `.mp4,.mov,.flv,.f4v,.mkv,.rm,.rmvb,.m4v,.mpg,.mpeg,.ts` 的文件输入。
3. 上传视频文件，等待进入编辑页：标题输入框 `placeholder` 含“填写标题…”，正文是 `.tiptap.ProseMirror`（`contenteditable`）。
4. 填标题与正文：
   - **标题上限 20 字**（含符号/空格要数；例如 `90%代码由AI写≠90%程序员失业`）。
   - 正文可带简介、来源与 `#话题`。
5. 点击底部红色“发布”按钮（有时不在可访问文本树里，可用 `snapshot -i` / `eval` 找带“发布”的可见元素，或按已确认的页面坐标点击；不要重复点）。
6. 成功标志：跳转到 `/publish/success` 或 `/publish/publish?published=true` 并出现“发布成功”；随后到“笔记管理”（`https://creator.xiaohongshu.com/new/note-manager`）确认标题、发布时间与状态。

## 发布前检查

- 视频时长/内容与用户要求一致；字幕或文案不含涉台、涉政等敏感表述（如把台湾当作主权实体的说法）。
- 标题不超 20 字；正文按用户确认版本。
- 完成后回报：标题、时长、发布时间、是否成功以及笔记管理中的状态。
