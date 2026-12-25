---
name: write-h3-prompt
description: 设计阶段：把创作需求写成 H3 生图/生视频可执行的 brief 或 shot spec 与提示词文件——选任务形态（T2I / Edit / 两段式 / I2V / R2V）、选参考图与裁切、写提示词（模型实测行为、表情动作单元、左右坐标、数字与结构锚点）、填几何锚点。写或改 H3 图像/视频提示词、决定用哪种形态、或准备交给 h3-image-worker / h3-video-worker 的输入时使用。
metadata:
  version: 1.0.0
---

# write-h3-prompt：H3 提示词与镜头规格设计

设计阶段不碰 ComfyUI、不提交任务：产出的是 **brief/spec 文件 + prompt 文件**，交给 `h3-image-worker` / `h3-video-worker` 执行。

## 何时使用

- 写或修改图像 / 视频的 H3 提示词、参考图分工、验收锚点。
- 决定一张图用 T2I 还是 Edit、要不要拆两段式；一镜视频用 r2v 还是 i2v、首帧怎么定。
- 不适用：执行出图/渲染（用生成技能）、判断已有成图好坏（用 `verify-visual` 的流程）。

## 必读参考

- 图像模型行为：`references/behaviour-image.md`（负向无效、PE 必须关、4 MP 下限、数字超调、局部几何不听、参考图规则）。
- 表情：`references/expression.md`（动作单元对照、按部位词库、踩坑清单）。
- 视频：`references/video.md`（一镜一动作、露脸时长、尺寸/时长经验，以及 T2VA / I2VA / FL2VA / L2VA / Ref2VA 的段落结构与参考标签规则）。若本机另有 `h3-prompt-writing` 技能，可用它的示例补充细节，但不是必需依赖。
- 锚点与验收口径：`verify-visual/references/anchor-template.md`、`verify-visual/references/sanity.md`。

## 第一步：选形态，再写提示词

1. 结构 / 布局 / 空间关系重要 → **Edit**，用真实照片或已批准底图当 `<Picture 1>`；纯文字 T2I 只在「单一主体、背景不重要」时用。
2. 身份重要但人物小（<20% 画面高）→ 先 Edit 出**无人底板**，再用面部参考单独放人（两段式）；不要把「脸要对」和「人要小」压在一条提示词里。
3. 身份重要且人物大（>25%）→ 脸部头肩裁切当 `<Picture 1>`（脸占约 40%），全身比例与服装靠文字写，不叠第二张参考。
4. 只改一处（换光、加湿、连通柜台）→ Edit 写 "keep everything, change only X"，不重写整个场景。
5. 两个目标互相打架（比例 vs 身份、景别 vs 细节）→ 拆两段，不靠抽卡。
6. 形态选错时提示词再怎么改都救不回来：停下换形态。

## 第二步：锚点与参考

- 至少写 2 条可量化验收关系（长轴朝向、端点接触、关键比例、遮挡、接触阴影、机位仰角、Edit 未改区域），填进 `verify-visual/references/anchor-template.md`。
- 参考图先裁成目标尺寸比例；身份参考用头肩 1:1；全身参考会主导比例；纯色背景只用一张参考；不叠两张 4 MP 参考。
- Edit 必须写清「允许改的区域」与「必须保持的区域」。

## 第三步：写提示词（要点）

- 所有「不要 X」改写成正向描述；Prompt Enhancer 必须关（runner 已强制）。
- 数字会超调 8–10%：目标 7.3 写 7；比例类先减约 10%。
- 写画面里看得见的结构锚点（口袋、腰线、开口），不写厘米级局部几何。
- 幅度用「相对描述 + 毫米 + 方向」，一次只改一个部位；`small/faint/barely` 不响应。
- 左右写 `her own left/right` 或 `frame left/right`；换视角要重写正脸看不到的轮廓句。
- 角色/项目设定以项目文档为准；提示词里不出现作品名、角色名、演员名（除非明确要求）。

## 第四步：产出文件并交接

- 图像：`brief.json`（schema：`references/brief.schema.json`）+ `prompt.txt`，按 `gen-h3-image` 的输入契约填写。
- 视频：`spec.json`（schema：`references/spec.schema.json`）+ `prompt.txt`，`size` 两边为 32 倍数，露脸镜 `seconds ≤ 3`，长宽比与交付比例差异留给 `delivery.max_crop_pct`。
- 重试上限默认 2；写入文件，不只在对话里口头交代。
- 交接给 worker 时给出：project、shot、版本、输入路径、输出路径、验收锚点。
