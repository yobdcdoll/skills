# H3 视频镜头设计与提示词结构

自包含：本页给出 T2VA / I2VA / FL2VA / L2VA / Ref2VA 的字段与标签结构，以及 H3 视频在镜头层面的实测约束。若本机另有 `h3-prompt-writing` 技能，可用它的完整示例补充细节，但不是必需依赖。

## 一、模式与提示词结构

### 1. 基础模式（T2VA / I2VA / FL2VA / L2VA）

核心正文是三个字段，按此顺序：

```text
integrated_multimodal_description: [Shot 1] ...

overall_soundscape: ...

non_diegetic_music: ...
```

- `integrated_multimodal_description`：沿时间线描述画面、动作、镜头切换、说话人、对白/歌唱与画面内声音；`[Shot 1]` 开头先给整体风格（`Cinematic`、`live-action`、`2D-animated`、`3D CG` 等）与初始构图。
- `overall_soundscape`：整段的环境声、动作声、非语言人声。
- `non_diegetic_music`：角色听不到、只有观众听到的背景音乐。

**首行对齐指令**（后面空一行再接三个核心字段）：

| 模式 | 首行 | 写法要点 |
| --- | --- | --- |
| T2VA | 无 | 直接从三个核心字段开始 |
| I2VA | `For the target video, at 0.00 seconds into the target video, <Picture 1> (from [Shot 1]) is fully referenced.` | 首帧锚点 → 动作开始 → 连续发展 → 结果或反应；身份、服装、颜色、关键物、空间关系保持一致 |
| FL2VA | `How the reference pictures align with the target video — Picture 1 (from Shot 1) aligns with the 0.00-second mark of the target video; Picture 2 (from Shot N) aligns with the S.SS-second mark of the target video.` | 首帧状态 → 中间可观察变化 → 差异逐步收窄 → 末帧状态；通常单镜头，末帧必须由最后一个 `[Shot N]` 到达 |
| L2VA | `How the reference pictures align with the target video — <Picture 1> (from [Shot N]) aligns with the S.SS-second mark of the target video.` | 由意图和末帧反推合理的前置状态 → 明确的动作与过渡路径 → 末镜逐步收敛 → 落到末帧 |

这里 `N` 是最后一个镜头序号，`S.SS` 是有效视频时长，保留两位小数。

### 2. 全参考模式（Ref2VA）

输出固定六个段落，按此顺序：

| 段落 | 作用 |
| --- | --- |
| `subject_definitions` | 定义被引用的内容及其参考标签 |
| `summary` | 任务类型、目标视频与主要参考关系 |
| `retention_analysis` | 每个被引用内容如何被保留 / 部分保留 / 迁移 / 复用 |
| `detailed_description` | 按播放顺序描述画面、动作、镜头、声音与对白 |
| `overall_soundscape` | 环境声与动作声 |
| `non_diegetic_music` | 观众可听、角色听不到的音乐 |

四类标签，同一标签在所有段落里含义不变：

| 标签 | 含义 |
| --- | --- |
| `<Subject N>` | 可复用/可修改的可见主体（人、物、场景、服装、动作、表情、姿态、风格） |
| `<Picture N>` | 作为具体帧、关键帧或构图锚点的参考图 |
| `<Video N>` | 提供剪辑来源、延续起点或整体时间结构的参考视频 |
| `<Audio N>` | 被复制或引用的音频 |

- `<Picture N>` 只在图片本身作为某镜的首帧、关键帧、末帧、编辑关键帧或构图锚点时单独成条；只用于定义角色/场景/服装/风格时，写进对应 `<Subject N>` 的定义里。
- 一个 `<Subject N>` 可以来自多个参考资产；同时说明每个资产提供什么。
- 写完一切参照内容就出现在 `detailed_description` 对应的镜头里，不写剧情梗概式的抽象总结。

### 3. 通用输出规则

- 改写正文用英文写；对白、歌词与画面内可见文字保留原语言（对白/歌词放在 `<d>…</d>` 里）。
- 每个镜头写清：构图、主体外观与位置、环境与光、动作与状态变化、镜头运动、当下声音、以及参考内容实际出现/生效的时刻。
- 总时长与请求时长一致；少用空泛形容词，多写可核对的具体细节。

## 二、选模式

| 需求 | 模式 | spec `type` |
| --- | --- | --- |
| 首帧已批准，只做动作延续 | I2V（首帧驱动） | `i2v`（需 `first_frame`） |
| 身份/造型要靠参考图锁 | Ref2V（多参考图 + 文本） | `r2v`（`refs` 有序） |
| 纯文本起片 | T2V/T2VA | 由调用流程扩展（`gen-h3-video` 当前接线 r2v/i2v） |

## 三、镜头参数实测

- **一个镜头只做一个动作**，动作完成后保持；不要在一个 prompt 里串两个动作或一次转向+表情+移动。
- **露脸镜 ≤ 3 秒**（身份窗口）；长镜头拆多段或改用不见脸/背影/手部。
- 人脸镜短边建议 768（608×1056 的 0.64 MP 在 3 秒内躯干漂移 35–41 px；768×1344 实测 0.05 px）。
- r2v 参考一般要两张：对应角度 + 正面；`ref_image_size` 默认 `max`（`match` 需按项目 A/B 决定，不要默默改）。
- 生成帧数对齐 17k+5（24 fps）；2 秒约 16–18 分钟（按本机档位），按 2–3 秒设计镜头；turbo 少步数会明显掉身份余弦，终版不用。
- 身份最终形态可用 Ref2V + 多角度参考；逐帧换脸/LoRA 等其它路线是否可行由项目决定。

## 四、spec 关键字段（详见 `spec.schema.json`）

- `refs`：有序，对应提示词里的 `<Picture 1..n>`；`role` 取 `front / 3q / profile / lowhead / scene / other`。
- `acceptance`：`angle`、`faces`（0 = 无人镜；>0 要求抽样帧出现）、`camera_roi`（雨/蒸汽/反光时的静态 ROI）、`reflection_roi`（允许倒影的区域）、`min_face_px`、`faces_max`。
- `delivery`：`aspect`、`max_crop_pct`、`min_width`；与 `size` 不同比例时靠这组值判断裁剪是否可接受。
- `trim`：`[start, duration]`，交付时长，也是 postflight 校验的时长。
- `output`：PASS 后复制的相对路径（相对项目根）。

## 五、连续性

- 同一角色跨镜使用同一段 `subject_definitions` / 外貌描述；参考角色卡与分镜的连续性锁（服装、道具状态、光的世界）。
- 提示词里不写作品名、角色名、演员名；画面内不要求生成可读文字（招牌、价签、罐身自编文字记为残留问题，后期处理）。
