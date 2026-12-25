# 表情提示词写法（H3 实测）

> 用途：把「某个表情」翻译成模型能执行的句子。**不要从形容词出发，从动作单元出发。**

## 一、方法：先定肌肉，再写字

扩散模型对**程度词**（small、faint、slightly、barely）几乎不响应，对**形状与位置词**（crease、dent、corner、millimetre、below the lens）响应明显。写法固定为三段：

```text
哪个部位 + 往哪动 + 动多少（相对中性） + 什么不能动
```

反例：「a shallow smile」→ 模型照常咧嘴。
正例：「the same face as the neutral cell, with exactly one change: the mouth corners lift two millimetres」。

## 二、表情 → 动作单元（AU）对照

| 表情 | 核心 AU | 一句话记法 | 常见串味 |
| --- | --- | --- | --- |
| 中性 | 无 | 眉平、眼亮、嘴闭合 | 写成「平静」会被做成微笑 |
| 浅笑 | AU12（嘴角上扬）+ 微弱 AU6（颊部） | 只有嘴角动，面颊不堆 | 写 `smile` 会变咧嘴；写 `parting` 会变呲牙 |
| 疲惫 | AU41（上睑下垂）+ 眼周容积略降 + 面部失张 | 只掉在眼睛那一圈 | 叠 AU1/AU4/AU15 会变成悲伤或不悦；叠「张嘴+低头」会变成打喷嚏 |
| 冷硬 | AU4（眉压低）+ AU23/24（唇收紧）+ 直视 | 眉压、嘴平、下颌绷 | 写「生气」会加皱眉与露齿 |
| 悲伤（对照，勿混用） | AU1（内侧眉上抬）+ AU15（嘴角下压） | 眉内角上、嘴角下垂 | 疲惫里误加这两项＝想哭 |
| 惊讶（对照） | AU1+AU2+AU5+AU26 | 眉全抬、眼睁、口开 | — |
| 愤怒（对照） | AU4+AU5+AU7+AU23 | 眉压、眼瞪、唇紧 | 冷硬再紧一档就会变成它 |

**疲惫的正确配方**：**眉与嘴保持中性**，只改眼睛——上睑遮住虹膜上缘一点点、眼神柔化但不下移、眼周保持正常饱满度。

## 三、成品句示例

**中性**

```text
Top left: neutral, mouth closed, no smile.
```

**浅笑**（相对描述，控幅度最有效）

```text
Top right: the same face as the top-left cell, with exactly one change — the corners of the mouth lift about
two millimetres, lips staying together. The mouth keeps its neutral width, the upper lip and the philtrum stay
as they are, the cheeks do not bunch, the eyes are identical to the neutral cell with no squinting and no
crinkling; only a single dimple appears on her right cheek, on the left side of the frame: a faint, soft,
shallow dimple about a centimetre outside the mouth corner — a gentle dip in the skin only a few millimetres
deep, its shading diffuse and light so it shows as a soft shadow rather than a hole, the skin around it smooth
and unlined, with no second line or fold beside the mouth.
```

**疲惫**

```text
Bottom left: tired, but only mildly — the brows stay exactly as in the neutral cell and the face keeps its
normal fullness, with no hollows, no shadows and no lines around the eyes. The only difference from the
neutral cell is a little weight in the lids: they rest slightly lower, just touching the very top edge of
each iris, with the gaze soft and level. The mouth keeps its neutral width and its neutral corner height,
the lips just meeting. It is the face of someone at the end of a long day, not someone exhausted.
```

**冷硬**

```text
Bottom right: cold and hard, jaw set, brows slightly lowered, mouth closed.
```

## 四、按部位的词库

| 部位 | 可用短语 | 备注 |
| --- | --- | --- |
| 眉 | `brows exactly as in the neutral cell, untouched` / `brows sit lower and flatter, level across, no arch` | 内侧上抬 = 悲伤，慎用 |
| 眼 | `upper lids rest slightly lower, just touching the top edge of the iris` / `gaze soft and level` / `eyes open and level with the lens` | 别写 `half-mast`（喷嚏感）、别写 `drifting downward` |
| 眼周 | `the face keeps its normal fullness, no hollows, no shadows` / `the skin around the eyes smooth and unlined` | 写 `hollowed` 会显病态 |
| 颊 | `cheeks stay smooth and full` / `the smile is carried by the mouth corners alone` | 逐条禁止一处 = 褶子转移到另一处 |
| 嘴 | `lips just meeting` / `corners at their neutral height` / `barely apart, teeth hidden` | 嘴角下压 = 不悦/悲伤 |
| 酒窝 | `a single faint dimple … a soft shadow rather than a hole` | 写 `crease/line` 得线；`pea-sized dent` 得深槽 |
| 下颌 | `jaw still` / `jaw set` | 疲惫用 still，冷硬用 set |
| 头 | `head level and square to the camera` | 前倾会引发「打喷嚏/点头」 |

## 五、实测踩坑清单

| 写法 | 实际结果 | 原因 |
| --- | --- | --- |
| `smile` + `lips just parting` | 眯眼呲牙 | `parting` 是张嘴，与 `shallow` 矛盾 |
| `small` / `faint` / `barely` | 无变化 | 程度词不被执行 |
| `the faint crease of one dimple` | 两条平行短褶 | `crease` 是线，且「一」不被计数 |
| 嘴角下压（哪怕几毫米） | 不高兴 / 委屈 | AU15 是悲伤与不悦的核心 |
| 眉内侧上抬 | 想哭 | AU1 |
| 半垂眼 + 张嘴 + 低头 | 打喷嚏前 | 三个「动作进行中」叠加 |
| 眼窝变浅 / `hollowed` | 像熬了两夜、病态 | 容积变化过头 |
| 反复写「不要褶、不许有折线」 | 褶反而变多 | 提及即激活；换成正面的「整片平面」描述 |
| 只修画面左半边 | 褶转移到画右 | 脸是双侧的，必须成对描述 |
| 四格重画改一格 | 其它三格漂移 | 改单格应合成，不要整张重跑 |

## 六、来源

- FACS 动作单元定义与编号（AU1/4/12/15/23/24/41/43 等）：Paul Ekman 的 Facial Action Coding System；本文用通用编号约定。
- 疲劳编码方案（AU 组合用于驾驶疲劳检测）：[Fatigue Coding Scheme, ACM](https://dlnext.acm.org/doi/pdf/10.1145/3638209.3638225?download=true)
- AU4 / AU41 在面部编码中的判读示例：[Scientific Reports, 2023](https://www.nature.com/articles/s41598-023-42982-6.pdf)
- 其余结论来自对 MiniMax H3 Image 的实测 A/B 对照。

**一句话**：形容词靠不住，动作靠得住；眉毛和嘴角管「情绪方向」，眼皮和眼周管「能量高低」。
