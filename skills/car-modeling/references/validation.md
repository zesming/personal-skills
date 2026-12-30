# 固定机位复检

在 Blender 中给每张参考图保存相机，隐藏地台和背景。照片先转正，保持原比例。配置中的路径相对 JSON 文件。每轮使用新的空输出目录。可只给 `size` 检查模型，提供 `photo` 时从图片读取尺寸。两者同时提供会核对尺寸。

```json
[
  {
    "camera": "Side",
    "photo": "side.jpg",
    "size": [1200, 800],
    "mask": "side-mask.png",
    "points": {"HubFront": [325, 410], "HubRear": [932, 410]},
    "regions": {"front_arch": [230, 325, 190, 170]}
  },
  {"camera": "Rear", "size": [800, 600]},
  {"camera": "Interior", "photo": "interior.jpg", "silhouette": false}
]
```

`points` 把对象原点对应到照片上的像素。用跟随几何的空物体标记轮心等特征。相机和标记须在当前视图层参与求值。可用眼睛图标隐藏，勿禁用视口或排除所在集合。坐标从左上开始。局部区域为 `[x, y, 宽, 高]`，必须位于图内。可选 `mask` 是同尺寸白车黑底轮廓图。测形时模型宜用不透明白模。

默认检查轮廓。内饰或特写铺满画面时设 `silhouette: false`，仍检查画面非空并输出叠图和像素差异，跳过轮廓与 `mask`。基线和当前视角须使用相同模式。旧报告没有该字段时按 `true` 处理。

```sh
blender -b car.blend --python-exit-code 1 -P "$SKILL_DIR/scripts/check_views.py" -- views.json checks/01
blender -b car.blend --python-exit-code 1 -P "$SKILL_DIR/scripts/check_views.py" -- views.json checks/02 checks/01
```

按配置顺序查看各目录的 `render.png`、轮廓模式下的 `mask.png` 和有照片时的 `overlay.png`。配置区域后，`region_outputs` 记录区域名和编号目录，目录内保存局部渲染及照片叠图。`photo_match` 给出点偏差及参考轮廓的整图和局部 IoU，两张遮罩在区域内均为空时 IoU 为 `null`，均填满时为 1，不能据此验内部细节。

第三个参数指定基线目录，核对相机投影、照片、尺寸、区域、轮廓模式及部分渲染设置后，`version_diff` 给出两次渲染的像素差异和可用的轮廓 IoU。`pixel_diff.png` 的亮度表示最大通道差，量化后超过 1/255 的任一 RGBA 通道差计为变化像素。轮廓模式还输出 `version_overlay.png`，灰色为共有轮廓，绿色为新增，紫色为移除。

旧版报告顶层的 `points`、`max_error_px` 和 `iou` 已迁入 `photo_match`，其中 `iou` 对应 `silhouette_iou.whole`。更早的基线缺少核对信息，需用当前脚本重新生成。

基线须由同一脚本生成，且按相同顺序配置视角。光照、材质和采样噪声会影响像素差异。整体偏移先复核机位，用预留特征或视角验证。

分项记录依据、偏差与待核区域。外形看配准实拍和局部轮廓，曲面看同位置截面与高光，装配看间隙和运动，涂装看逐处成品特写。版本间 IoU 只反映两次渲染的剪影变化，不能当作实车还原度。
