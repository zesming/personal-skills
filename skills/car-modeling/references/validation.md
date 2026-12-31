# 固定机位复检

照片转正并保留比例。每张参考图保存一台相机，隐藏地台和背景。相机、标记和网格须在当前视图层参与求值。配置路径相对 JSON 文件，像素坐标从左上角起算。容差按参考图预定，示例值仅供说明。

```json
[
  {
    "camera": "Side",
    "photo": "side.jpg",
    "evidence": {"subject": "real", "source": "orbit.mov", "time_s": 4.2, "use": "fit"},
    "points": {"HubFront": [325, 410], "HubRear": [932, 410]},
    "edges": {"nose": ["left", 74, 535, 5]},
    "contours": {
      "roof": {"side": "top", "reference": [[465,290],[536,230],[605,210],[650,208]], "tolerance": 4},
      "seam": {"object": "Door", "vertices": [16,17,18,19], "reference": [[435,476],[600,462],[805,425]], "tolerance": 5}
    },
    "regions": {"front_arch": [230,325,190,170]}
  },
  {"camera": "Rear", "size": [800,600]},
  {"camera": "Interior", "photo": "interior.jpg", "silhouette": false}
]
```

## 分开记录来源

新机位填 `evidence`。从选帧清单复制 `photo` 和 `evidence`，按配置位置调整路径。裁切后指向实际量测图，保留原始来源和时间。照片省略 `time_s`。用唯一片名或来源标识区分同名视频。

- `subject` 按画面内容区分实车 `real`、车模 `model` 和效果图 `render`。`use` 默认校形 `fit`，预留机位写 `holdout`。照片用原图的唯一标识，图集页另记。原图、裁切、转载和相邻帧不可跨用途复用。
- 有来源时，`evidence.json` 按对象和用途列出机位，未标注的旧图列为 `unclassified`，无图自检不参与。来源随基线锁定。
- 按组分别汇报，先列同版实车差异。车模超差逐项归因。若同版实车证实为缩比简化，保留原测值和依据，标为不适用于实车，不改实车造型、不计通过。无法解释的差异继续待核。
- 按方向和关键特征逐项列出实车校形、独立复验的机位及缺口。总张数、重复角度、自检渲染均不算新增实车覆盖。改动要在原角度及其他可见角度对照，实车覆盖或独立复验不足标待核。

## 先列测项

用实拍标注 `contours`，每个名称对应一段可见边界。标出端点，在转折处加密。缺证据或尚未绑定的项写 `null`，保留待核。禁止用待测模型生成参考。

- **外缘**用 `side` 从指定画边找第一个前景像素。上、下沿按 x 递增，左、右沿按 y 递增，按行或列逐像素比对。回折处分段。内凹开口若被外缘挡住，改用网格边。
- **零件边界**用 `object` 和沿边相邻的求值网格顶点编号 `vertices`。只绑定对应的可见区间，闭合时两条折线均重复首点。脚本投影后沿两条线双向采样，测到对侧折线的最近距离。投影不检查遮挡，须看成品叠图确认可见性和转折。
- **辅助检查**用 `points` 核对象原点，`edges` 抽测单点 `[起始边,x,y,容差]`，`mask` 提供同尺寸白车黑底剪影。整图和局部 IoU 只衡量剪影重合。用 `regions` 指定局部 `[x,y,宽,高]`。
- **无照片**只给 `size` 作自检。同时给图和尺寸时须一致。内饰等满幅特写设 `silhouette: false`，跳过剪影与遮罩，禁用外缘扫描，仍可对照网格边。

## 运行和判读

每轮使用空目录。可选第三个参数为基线目录。

```sh
blender -b car.blend --python-exit-code 1 -P "$SKILL_DIR/scripts/check_views.py" -- views.json checks/01
blender -b car.blend --python-exit-code 1 -P "$SKILL_DIR/scripts/check_views.py" -- views.json checks/02 checks/01
```

1. 按机位查看 `render.png`、`overlay.png` 和局部目录。`contours.png` 中蓝线为参考，橙线为模型。检查起止、转折和持续错位，目视不符仍需返工。
2. 在 `report.json` 查 `photo_match.contours`。看最大值、最差位置、偏移向量及最长同向区间。向右、向下为正。同向区间按参考线顺序统计主偏移方向一致且该方向偏差至少半个像素的连续采样。按每段最大距离判定，均值只作辅助。
3. `contour_coverage` 分列计划、已测、完整覆盖、通过、超差和待核。缺点或缺绑定不能通过。声明的线段超差或待核、单点超差或未命中，均写完报告再返回非零。未列线段的照片标待核，兼容旧配置。退出码为零或 `reference_contour_measured` 为真均不代表整车通过。
4. 基线锁定机位、参考图、测项、尺寸和部分渲染设置。`version_diff.contours` 是两轮均完整覆盖的误差变化，正值为退步。`pixel_diff.png` 和 `version_overlay.png` 仅显示版本变化，绿色为新增、紫色为移除。更换脚本、测量配置或网格绑定后重建基线。
