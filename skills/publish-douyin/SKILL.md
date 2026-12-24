---
name: publish-douyin
description: 把本地视频发布到抖音创作者中心（创作者平台），使用 agent-browser CLI 的持久登录 profile/session 完成上传、标题与描述填写、发布等待和作品状态检查。用户要求发布/上传视频到抖音、查看抖音作品审核状态时使用。
metadata:
  version: 1.0.2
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

不要同时让两个 agent 共用 `social` 会话；抖音与小红书共用同一 profile，也不得并行发布，上一个任务 `close` 后再开下一个。

## 发布流程

1. 打开 `https://creator.douyin.com/creator-micro/content/upload`。
2. 对页面的 `input[type=file]` 设置视频（MP4）路径；上传后页面进入 `/creator-micro/content/post/video?...` 编辑页。
3. 填写 `input[placeholder*='填写作品标题']`（标题）和 `div[contenteditable=true]`（作品描述/正文，可写简介、来源、`#话题`）：
   - **标题**：简短明确，按页面字数计数填写（建议 ≤30 字，实际上限以页面提示为准），不要用超长标题塞描述。
   - **描述与话题**：简洁，建议 ≤200 字（含话题），以页面提示为准；话题用 `#话题` 内嵌在描述里，3–5 个（1–2 个精准 + 2–3 个泛词），不要全堆在末尾或堆无关热词。
4. 设置封面：点“选择封面”，选清晰帧或上传用户提供的封面；竖版 9:16（建议 1080×1920），避开默认黑帧/随机帧；若页面同时要求横版封面，用 16:9 裁切上传；标题字避开底部和右侧互动区。
5. 设置自主声明（**单选**）：发布页“自主声明”中选“内容由 AI 生成”。视频含 AI 生成画面、AI 配音/克隆声音、AI 数字人或 AI 配图时必选；它不能靠标题里写“AI 生成”替代。若同时命中“含营销推广信息”“虚构演绎”等其他声明，先问用户选哪一个，不要自行取舍。虚构演绎类内容需在视频画面内显著标注“虚构演绎，仅供娱乐”（写在简介里无效）。
6. 点击“发布”按钮；如需定时，在发布页设置发布时间（实测约当前 +2 小时至 14 天，以页面提示为准；不足 2 小时回退立即发布）。页面跳到“内容管理”并出现“作品上传中，请勿关闭页面…%”提示。
7. **保持页面/浏览器打开，等上传到 100% 并自动发布完成**（上传中不要 `close`，否则会中断）。
8. 核验：在 `https://creator.douyin.com/creator-micro/content/manage` 看到该标题，初始状态通常为“审核中”，随后变为已发布；“审核中/未通过”筛选下不应有异常项才算正常。

## 审核注意事项

- **站外导流**：不留微信/QQ/手机号/二维码/外链；不用“主页有惊喜”“VX”“绿泡泡”“看个性签名”等谐音、缩写或暗示话术；口播、字幕、背景、评论区同样检测。
- **夸大与绝对化**：不用“最、第一、唯一、全网最低价、100%、包过、稳赚不赔、零风险”等；不做无法验证的虚假承诺或效果保证。
- **无资质专业内容**：医疗/医美、金融、法律等不输出诊疗、荐股、投资建议。
- **诱导互动与低质**：不求赞/求关注/转发抽奖/互关互赞；不批量发布模板化、同质化或低质 AI 内容；不搬运抄袭。
- **敏感表述**：不含涉政、涉台等敏感内容（如把台湾当作主权实体的说法）。
- **虚构演绎**：剧情摆拍须在画面内显著标注“虚构演绎，仅供娱乐”，并选对应声明。
- 遇到验证码、风控提示或登录异常立刻停手，交给用户处理，不要绕过；一次只发一条，不批量连续发布。

## 发布前检查

- 视频时长/内容与用户要求一致；字幕或文案不含涉台、涉政等敏感表述（如把台湾当作主权实体的说法）。
- 标题按页面计数限制填写，简短明确；描述与话题符合上限；封面已选 9:16 且清晰；AI 内容已在自主声明中选择“内容由 AI 生成”。
- 完成后回报：标题、时长、发布时间、封面来源、话题、实际选择的自主声明、上传是否完成、审核状态；异常时说明观察到的提示，不虚构结果。
