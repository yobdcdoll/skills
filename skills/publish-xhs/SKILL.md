---
name: publish-xhs
description: 把本地视频发布到小红书创作服务平台（发布视频笔记），使用 agent-browser CLI 的持久登录 profile/session 完成上传、标题与正文填写、发布和笔记状态检查。用户要求发布/上传视频到小红书、查看小红书笔记审核状态时使用。
metadata:
  version: 1.0.2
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

不要同时让两个 agent 共用 `social` 会话；小红书与抖音共用同一 profile，也不得并行发布，上一个任务 `close` 后再开下一个。

## 发布流程

1. 打开 `https://creator.xiaohongshu.com/new/note-manager` 或创作首页。
2. 点击“发布视频笔记”/“发布笔记”，进入上传页；页面有接受 `.mp4,.mov,.flv,.f4v,.mkv,.rm,.rmvb,.m4v,.mpg,.mpeg,.ts` 的文件输入。
3. 上传视频文件，等待进入编辑页：标题输入框 `placeholder` 含“填写标题…”，正文是 `.tiptap.ProseMirror`（`contenteditable`）。
4. 填标题与正文：
   - **标题上限 20 字**（含符号/空格要数；例如 `90%代码由AI写≠90%程序员失业`）；核心关键词放前 10–13 字。
   - 正文上限 1000 字，可带简介、来源与 `#话题`；话题写在正文里，**最多 10 个**，建议 5–8 个（1 个大词 + 2–3 个精准长尾 + 1 个人群/场景词），不要堆无关热词。
5. 设置封面：写入视频后点“选择封面”，上传用户提供的封面，或选一帧清晰画面；用 3:4 裁切（建议 1080×1440），主体居中偏上，文字距四边留 ≥8% 边距。不要把 9:16 原图直接当封面（信息流会上下裁切）。
6. 设置内容声明：
   - **AI 标注**：发布页点“添加内容类型声明”，选择“笔记含 AI 合成内容”。视频含 AI 生成画面、AI 配音/克隆声音、AI 数字人或 AI 配图时必选；只在正文写“含 AI 生成”不能替代平台选项。
   - “原创声明”等按用户确认勾选；定时发布按用户要求设置，否则立即发布。定时可选范围以页面时间选择器为准（实测上限约 14 天）；脚本化批量定时有被判“AI 工具托管运营”的风控风险，默认不批量定时。
7. 点击底部红色“发布”按钮（有时不在可访问文本树里，可用 `snapshot -i` / `eval` 找带“发布”的可见元素，或按已确认的页面坐标点击；不要重复点）。
8. 成功标志：跳转到 `/publish/success` 或 `/publish/publish?published=true` 并出现“发布成功”；随后到“笔记管理”（`https://creator.xiaohongshu.com/new/note-manager`）确认标题、发布时间与状态。

## 审核注意事项

- **站外导流**（处罚最重）：笔记、封面、视频、简介、评论都不留微信/QQ/手机号/二维码/外链，也不用谐音、缩写、拆字或“看主页/私信领取/评论区置顶”等暗示。
- **夸大与绝对化**：不用“最、第一、唯一、100%、根治、永不反弹、零风险”等极限词或虚假承诺；不标题党。
- **无资质专业内容**：医疗/医美、金融、法律等不输出诊疗、荐股、投资建议；不做效果保证或夸张前后对比。
- **诱导互动与低质**：不求赞/求关注/转发抽奖/互关互赞；不批量或高频发布同质化内容。
- **敏感表述**：不含涉政、涉台等敏感内容（如把台湾当作主权实体的说法）。
- **AI 内容**：未标注 AI 合成内容是 2026 年重点；小红书为 AI 初审 + 人工复核，并会回溯巡检旧笔记。
- 遇到验证码、风控提示或登录异常立刻停手，交给用户处理，不要绕过；一次只发一篇，不批量/脚本化连续发布。

## 发布前检查

- 视频时长/内容与用户要求一致；字幕或文案不含涉台、涉政等敏感表述（如把台湾当作主权实体的说法）。
- 标题不超 20 字；正文不超 1000 字；话题 ≤10 个；封面已选 3:4 且清晰；AI 内容已选“笔记含 AI 合成内容”。
- 完成后回报：标题、时长、发布时间、封面来源、话题、实际勾选的内容声明、是否成功以及笔记管理中的状态。
