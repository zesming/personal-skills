"""Render calibrated Blender cameras and compare against upright reference images."""
import json
import math
import sys
from pathlib import Path

import bpy
import numpy as np
from bpy_extras.object_utils import world_to_camera_view


def pixels(path):
    # Compare the display values of both saved images in the same color space.
    image = bpy.data.images.load(str(path), check_existing=False)
    try:
        image.colorspace_settings.name = "Non-Color"
        w, h = image.size
        if not w or not h:
            raise ValueError(f"Cannot decode {path}")
        rgba = np.empty(w * h * 4, dtype=np.float32)
        image.pixels.foreach_get(rgba)
        return rgba.reshape(h, w, 4)
    finally:
        bpy.data.images.remove(image)


def save_overlay(path, photo, render):
    h, w = photo.shape[:2]
    image = bpy.data.images.new("Overlay", width=w, height=h, alpha=False)
    try:
        image.colorspace_settings.name = "Non-Color"
        # Blender returns straight alpha for ordinary PNG files.
        mix = render[:, :, 3:] * 0.5
        photo[:, :, :3] += mix * (render[:, :, :3] - photo[:, :, :3])
        photo[:, :, 3] = 1
        image.pixels.foreach_set(photo.ravel())
        image.file_format = "PNG"
        image.filepath_raw = str(path)
        image.save()
    finally:
        bpy.data.images.remove(image)


def check(scene, view, root, dest):
    camera = scene.objects[view["camera"]]
    if camera.type != "CAMERA" or camera.data.type not in {"PERSP", "ORTHO"}:
        raise ValueError(f"Expected perspective or orthographic camera: {camera.name}")
    scene.camera = camera
    photo = pixels(root / view["photo"])
    h, w = photo.shape[:2]
    r = scene.render
    r.resolution_x, r.resolution_y = w, h
    bpy.context.view_layer.update()
    deps = bpy.context.evaluated_depsgraph_get()
    cam = camera.evaluated_get(deps)
    projection = cam.calc_matrix_camera(deps, x=w, y=h) @ cam.matrix_world.normalized().inverted()
    report = {"camera": camera.name, "photo": view["photo"], "size": [w, h],
              "projection": np.asarray(projection).round(6).tolist()}
    for name, target in view.get("points", {}).items():
        obj = scene.objects[name].evaluated_get(deps)
        uv = world_to_camera_view(scene, cam, obj.matrix_world.translation)
        if uv.z <= 0:
            raise ValueError(f"{name} is behind {camera.name}")
        x, y = w * uv.x, h * (1 - uv.y)
        if len(target) != 2 or not (0 <= target[0] <= w and 0 <= target[1] <= h):
            raise ValueError(f"Expected pixel coordinates inside {view['photo']}: {name}")
        dx, dy = x - target[0], y - target[1]
        report.setdefault("points", {})[name] = {
            "dx_px": round(dx, 2), "dy_px": round(dy, 2),
            "error_px": round(math.hypot(dx, dy), 2),
        }
    if "points" in report:
        report["max_error_px"] = max(p["error_px"] for p in report["points"].values())
    r.filepath = str(dest / "render.png")
    bpy.ops.render.render(write_still=True)
    if scene.camera != camera:
        raise ValueError(f"Timeline changed the camera for {camera.name}")
    rendered = pixels(r.filepath)
    if rendered.shape != photo.shape:
        raise ValueError(f"Resolution mismatch for {camera.name}")
    foreground = rendered[:, :, 3] >= 0.5
    if not foreground.any() or foreground.all():
        raise ValueError(f"Check framing, alpha and background for {camera.name}")
    if "mask" in view:
        mask = pixels(root / view["mask"])[:, :, 0] >= 0.5
        if mask.shape != foreground.shape or not mask.any() or mask.all():
            raise ValueError(f"Expected matching binary silhouette: {view['mask']}")
        report["iou"] = round(float((mask & foreground).sum() / (mask | foreground).sum()), 5)
    save_overlay(dest / "overlay.png", photo, rendered)
    return report


def main(config, output):
    config, output = Path(config).resolve(), Path(output).resolve()
    views = json.loads(config.read_text(encoding="utf-8"))
    if not isinstance(views, list) or not views:
        raise ValueError("Provide a non-empty JSON array of views")
    scene = bpy.context.scene
    r = scene.render
    r.resolution_percentage = 100
    r.pixel_aspect_x = r.pixel_aspect_y = 1
    r.use_border = r.use_compositing = r.use_sequencer = False
    r.film_transparent = True
    r.image_settings.file_format = "PNG"
    r.image_settings.color_mode = "RGBA"
    r.image_settings.color_depth = "8"
    output.mkdir(parents=True, exist_ok=True)
    if any(output.iterdir()):
        raise FileExistsError(f"Use an empty output directory: {output}")
    reports = []
    for i, view in enumerate(views, 1):
        dest = output / f"{i:02d}"
        dest.mkdir(parents=True, exist_ok=False)
        reports.append(check(scene, view, config.parent, dest))
    (output / "report.json").write_text(
        json.dumps(reports, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main(*sys.argv[sys.argv.index("--") + 1:])
