"""Render fixed Blender views and compare photos or an earlier run."""
import hashlib
import json
import math
import sys
from pathlib import Path

import bpy
import numpy as np
from bpy_extras.object_utils import world_to_camera_view

sys.path.insert(0, str(Path(__file__).resolve().parent))
import contours


def pixels(path):
    # Read saved display values without applying a color transform.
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


def save_png(path, rgba):
    h, w = rgba.shape[:2]
    image = bpy.data.images.new("Check view", width=w, height=h, alpha=True)
    try:
        image.colorspace_settings.name = "Non-Color"
        image.pixels.foreach_set(np.ascontiguousarray(rgba, dtype=np.float32).ravel())
        image.file_format = "PNG"
        image.filepath_raw = str(path)
        image.save()
    finally:
        bpy.data.images.remove(image)


def save_mask(path, foreground):
    rgba = np.ones((*foreground.shape, 4), dtype=np.float32)
    rgba[:, :, :3] = foreground[:, :, None]
    save_png(path, rgba)


def photo_overlay(photo, render):
    rgba = photo.copy()
    mix = render[:, :, 3:] * 0.5
    rgba[:, :, :3] += mix * (render[:, :, :3] - rgba[:, :, :3])
    rgba[:, :, 3] = 1
    return rgba


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def integer_list(value, length):
    return (isinstance(value, list) and len(value) == length
            and all(type(n) is int for n in value))


def regions_for(view, w, h):
    regions = view.get("regions", {})
    if not isinstance(regions, dict):
        raise ValueError("regions must map names to [x,y,width,height]")
    for name, rect in regions.items():
        if not name or not integer_list(rect, 4):
            raise ValueError(f"Invalid region: {name}={rect}")
        x, y, rw, rh = rect
        if x < 0 or y < 0 or rw <= 0 or rh <= 0 or x + rw > w or y + rh > h:
            raise ValueError(f"Region outside image: {name}={rect}")
    return regions


def crop(array, rect):
    # Blender pixels start at bottom left; configuration starts at top left.
    x, y, w, h = rect
    height = array.shape[0]
    return array[height - y - h:height - y, x:x + w]


def iou(a, b):
    union = np.count_nonzero(a | b)
    return round(float(np.count_nonzero(a & b) / union), 5) if union else None


def silhouette_scores(a, b, regions):
    return {"whole": iou(a, b),
            "regions": {name: iou(crop(a, rect), crop(b, rect))
                        for name, rect in regions.items()}}


def edge_scores(foreground, edges):
    """Measure the first silhouette pixel seen from a specified image border."""
    h, w = foreground.shape
    scores = {}
    for name, sample in edges.items():
        if not name or not isinstance(sample, list) or len(sample) != 4:
            raise ValueError(f"Expected [side,x,y,tolerance] for edge {name}")
        side, x, y, limit = sample
        if (side not in ("left", "right", "top", "bottom")
                or not integer_list([x, y], 2) or not (0 <= x < w and 0 <= y < h)
                or type(limit) not in (int, float) or not math.isfinite(limit) or limit < 0):
            raise ValueError(f"Invalid edge {name}: {sample}")
        horizontal = side in ("left", "right")
        line = foreground[h - 1 - y] if horizontal else foreground[::-1, x]
        hits = np.flatnonzero(line)
        delta = None
        if hits.size:
            outer = int(hits[0 if side in ("left", "top") else -1])
            delta = outer - (x if horizontal else y)
        scores[name] = {"delta_px": delta, "ok": delta is not None and abs(delta) <= limit}
    return scores


def project_path(scene, camera, deps, spec, w, h):
    obj = scene.objects.get(spec["object"])
    if obj is None or obj.type != "MESH" or obj.hide_render:
        raise ValueError("Missing or hidden mesh")
    mesh = obj.evaluated_get(deps)
    if not mesh.is_evaluated:
        raise ValueError("Mesh excluded from evaluation")
    ids = spec["vertices"]
    links = {edge.key for edge in mesh.data.edges}
    if any(tuple(sorted((a, b))) not in links for a, b in zip(ids, ids[1:])):
        raise ValueError("Vertex path does not follow evaluated mesh edges")
    path = []
    for index in ids:
        p = mesh.matrix_world @ mesh.data.vertices[index].co
        u, v, depth = world_to_camera_view(scene, camera, p)
        if not (camera.data.clip_start <= depth <= camera.data.clip_end and 0 <= u <= 1 and 0 <= v <= 1):
            raise ValueError("Mesh path outside camera")
        path.append([w * u, h * (1 - v)])
    path = np.array(path)
    if np.ptp(path, axis=0).max() < 1:
        raise ValueError("Mesh path projects to less than one pixel")
    return path


def nearby_meshes(scene, cam, deps, w, h, side, result):
    """Hint only. A scene ray can hit geometry hidden by materials or render settings."""
    if "worst_at" not in result or cam.data.type not in {"ORTHO", "PERSP"}:
        return []
    from mathutils import Vector

    projection = cam.calc_matrix_camera(deps, x=w, y=h) @ cam.matrix_world.normalized().inverted()
    inverse = projection.inverted()
    x, y = np.add(result["worst_at"], result["delta_xy_px"])
    dx, dy = {"left": (1, 0), "right": (-1, 0), "top": (0, 1), "bottom": (0, -1)}[side]
    names = []
    for step in (0, 1, 2, 4):
        u, v = x + .5 + dx * step, y + .5 + dy * step
        if not (0 <= u < w and 0 <= v < h):
            break
        a, b = [inverse @ Vector((2*u/w - 1, 1 - 2*v/h, z, 1)) for z in (-1, 0)]
        start = a.xyz / a.w
        direction = (b.xyz / b.w - start).normalized()
        hit, _, _, _, obj, _ = scene.ray_cast(deps, start, direction, distance=cam.data.clip_end)
        if hit and obj.name not in names:
            names.append(obj.name)
    return names


def measure_contours(scene, cam, deps, plan, mask, overlay):
    h, w = mask.shape
    results = {}
    for name, spec in plan.items():
        if spec is None:
            results[name] = {"status": "pending", "reason": "No reference or binding"}
            continue
        guide = np.array(spec["reference"], dtype=float)
        if "side" in spec:
            ref, model = contours.scan(mask, spec["side"], guide)
            count = len(ref)
        else:
            try:
                path = project_path(scene, cam, deps, spec, w, h)
            except ValueError as error:
                results[name] = {"status": "pending", "reason": str(error)}
                continue
            ref, model, count = contours.pair(guide, path)
        results[name] = contours.score(ref, model, count, spec["tolerance"])
        if "side" in spec:
            results[name]["nearby_meshes"] = nearby_meshes(scene, cam, deps, w, h, spec["side"], results[name])
        # Show the actual samples, without connecting across missing hits.
        for pts, color in ((ref, (0, .85, 1)), (model, (1, .28, .03))):
            x, y = np.rint(pts[np.isfinite(pts).all(axis=1)]).astype(int).T
            overlay[h - 1 - y.clip(0, h - 1), x.clip(0, w - 1), :3] = color
    return results


def difference_scores(current, previous, regions):
    def measure(a, b):
        delta = np.abs(a - b)
        changed = np.any(np.rint(delta * 255.0) > 1, axis=2)
        return {"changed_pixels": int(changed.sum()),
                "changed_fraction": round(float(changed.mean()), 6),
                "mean_abs_rgba": round(float(delta.mean()), 6)}

    return {"whole": measure(current, previous),
            "regions": {name: measure(crop(current, rect), crop(previous, rect))
                        for name, rect in regions.items()}}


def save_version_overlay(path, current, previous):
    # Gray = shared silhouette, green = added, magenta = removed.
    now, old = current[:, :, 3] >= 0.5, previous[:, :, 3] >= 0.5
    rgba = np.zeros((*now.shape, 4), dtype=np.float32)
    rgba[:, :, 3] = 1
    rgba[now & old, :3] = (0.6, 0.6, 0.6)
    rgba[now & ~old, :3] = (0.1, 1.0, 0.2)
    rgba[old & ~now, :3] = (1.0, 0.1, 0.8)
    save_png(path, rgba)


def save_pixel_diff(path, current, previous):
    # Brightness shows the largest channel difference, including alpha.
    delta = np.rint(np.max(np.abs(current - previous), axis=2) * 255.0)
    delta[delta <= 1] = 0
    rgba = np.ones((*delta.shape, 4), dtype=np.float32)
    rgba[:, :, :3] = delta[:, :, None] / 255.0
    save_png(path, rgba)


def evidence_groups(views, root=None):
    """Keep capture subjects and held-out views separate without reweighting legacy checks."""
    groups = {}
    origins = {}
    for view in views:
        if "evidence" not in view:
            if view.get("photo"):
                groups.setdefault("unclassified", []).append(view["camera"])
            continue
        e = view["evidence"]
        if not view.get("photo") or not isinstance(e, dict):
            raise ValueError("evidence requires a reference image and a metadata object")
        subject, source, use = e.get("subject"), e.get("source"), e.get("use", "fit")
        if subject not in ("real", "model", "render") or use not in ("fit", "holdout"):
            raise ValueError(f"Invalid evidence subject or use: {view['camera']}")
        if not isinstance(source, str) or not source.strip():
            raise ValueError("Provide an evidence source")
        if "time_s" in e:
            t = e["time_s"]
            if type(t) not in (int, float) or not math.isfinite(t) or t < 0:
                raise ValueError("time_s must be finite and nonnegative")
        keys = [("source", source.strip(), e.get("time_s")), ("photo", view["photo"])]
        if root is not None:
            keys.append(("digest", digest(root / view["photo"])))
        for key in keys:
            if origins.setdefault(key, (subject, use)) != (subject, use):
                raise ValueError(f"Conflicting subject or use for {view['photo']}")
        groups.setdefault(f"{subject}/{use}", []).append(view["camera"])
    return groups


def check(scene, view, root, dest, baseline=None, baseline_dest=None):
    camera = scene.objects[view["camera"]]
    if camera.type != "CAMERA" or camera.data.type not in {"PERSP", "ORTHO"}:
        raise ValueError(f"Expected perspective or orthographic camera: {camera.name}")
    photo_name = view.get("photo")
    photo_path = root / photo_name if photo_name else None
    photo = pixels(photo_path) if photo_path else None
    size = view.get("size")
    if size is not None and (not integer_list(size, 2) or min(size) <= 0):
        raise ValueError("size must be [positive width, positive height]")
    if photo is not None:
        h, w = photo.shape[:2]
        if size is not None and size != [w, h]:
            raise ValueError(f"size does not match photo: {photo_name}")
    elif size is not None:
        w, h = size
    else:
        raise ValueError("Each view needs photo or size")
    regions = regions_for(view, w, h)
    silhouette = view.get("silhouette", True)
    if type(silhouette) is not bool:
        raise ValueError("silhouette must be true or false")
    edges = view.get("edges", {})
    if not isinstance(edges, dict) or (edges and not silhouette):
        raise ValueError("edges requires a name-to-sample map and silhouette mode")
    plan = view.get("contours", {})
    contours.validate(plan, w, h, silhouette)
    if plan and photo is None:
        raise ValueError("Contour references require a photo")
    scene.camera = camera
    r = scene.render
    r.resolution_x, r.resolution_y = w, h
    bpy.context.view_layer.update()
    deps = bpy.context.evaluated_depsgraph_get()
    cam = camera.evaluated_get(deps)
    if not cam.is_evaluated:
        raise ValueError(f"Camera disabled or excluded from evaluation: {camera.name}")
    projection = cam.calc_matrix_camera(deps, x=w, y=h) @ cam.matrix_world.normalized().inverted()
    report = {"camera": camera.name, "photo": photo_name, "size": [w, h],
              "silhouette": silhouette,
              "photo_sha256": digest(photo_path) if photo_path else None,
              "projection": np.asarray(projection).round(6).tolist(), "regions": regions,
              "render_settings": {"engine": r.engine,
                                  "view_transform": scene.view_settings.view_transform,
                                  "look": scene.view_settings.look,
                                  "exposure": scene.view_settings.exposure,
                                  "gamma": scene.view_settings.gamma}}
    if "evidence" in view:
        report["evidence"] = view["evidence"]
    if plan:
        report["contours"] = plan
    if view.get("points"):
        report["point_targets"] = view["points"]
    if edges:
        report["edges"] = edges
    if silhouette and "mask" in view:
        report["mask_sha256"] = digest(root / view["mask"])
    if baseline is not None:
        for key in ("edges", "mask_sha256", "point_targets", "contours", "evidence"):
            if baseline.get(key) != report.get(key):
                raise ValueError(f"Baseline {camera.name}: {key} differs")
        prior_silhouette = baseline.get("silhouette", True)
        if type(prior_silhouette) is not bool or prior_silhouette != silhouette:
            raise ValueError(f"Baseline {camera.name}: silhouette differs")
        for key in ("camera", "photo", "photo_sha256", "size", "regions", "render_settings"):
            if key not in baseline or baseline[key] != report[key]:
                raise ValueError(f"Baseline {camera.name}: {key} differs")
        if "projection" not in baseline or not np.allclose(
                baseline["projection"], report["projection"], rtol=0, atol=1e-6):
            raise ValueError(f"Baseline {camera.name}: camera projection differs")

    point_scores = {}
    for name, target in view.get("points", {}).items():
        if (not isinstance(target, list) or len(target) != 2
                or not all(isinstance(v, (int, float)) for v in target)
                or not (0 <= target[0] <= w and 0 <= target[1] <= h)):
            raise ValueError(f"Expected pixel coordinates inside image: {name}")
        obj = scene.objects[name].evaluated_get(deps)
        if not obj.is_evaluated:
            raise ValueError(f"Landmark disabled or excluded from evaluation: {name}")
        uv = world_to_camera_view(scene, cam, obj.matrix_world.translation)
        if uv.z <= 0:
            raise ValueError(f"{name} is behind {camera.name}")
        dx, dy = w * uv.x - target[0], h * (1 - uv.y) - target[1]
        point_scores[name] = {"dx_px": round(dx, 2), "dy_px": round(dy, 2),
                              "error_px": round(math.hypot(dx, dy), 2)}
    if edges or point_scores or photo is not None or (silhouette and "mask" in view):
        report["photo_match"] = {}
        if point_scores:
            report["photo_match"]["points"] = point_scores
            report["photo_match"]["max_error_px"] = max(p["error_px"] for p in point_scores.values())

    r.filepath = str(dest / "render.png")
    bpy.ops.render.render(write_still=True)
    if scene.camera != camera:
        raise ValueError(f"Timeline changed the camera for {camera.name}")
    rendered = pixels(r.filepath)
    if rendered.shape[:2] != (h, w):
        raise ValueError(f"Resolution mismatch for {camera.name}")
    foreground = rendered[:, :, 3] >= 0.5
    if not rendered[:, :, 3].any() or (silhouette and (not foreground.any() or foreground.all())):
        raise ValueError(f"Check framing, alpha and background for {camera.name}")
    if silhouette:
        save_mask(dest / "mask.png", foreground)
    if silhouette and "mask" in view:
        mask = pixels(root / view["mask"])[:, :, 0] >= 0.5
        if mask.shape != foreground.shape or not mask.any() or mask.all():
            raise ValueError(f"Expected matching binary silhouette: {view['mask']}")
        report["photo_match"]["silhouette_iou"] = silhouette_scores(foreground, mask, regions)
    if edges:
        report["photo_match"]["edges"] = edge_scores(foreground, edges)
    overlay = photo_overlay(photo, rendered) if photo is not None else None
    if overlay is not None:
        save_png(dest / "overlay.png", overlay)
        results = {}
        if plan:
            marked = overlay.copy()
            deps = bpy.context.evaluated_depsgraph_get()
            results = measure_contours(scene, camera.evaluated_get(deps), deps, plan, foreground, marked)
            report["photo_match"]["contours"] = results
            save_png(dest / "contours.png", marked)
        report["contour_coverage"] = contours.coverage(results)
        if silhouette:
            report["reference_contour_measured"] = bool(report["contour_coverage"]["measured"] or "mask" in view)
    if regions:
        report["region_outputs"] = []
        for i, (name, rect) in enumerate(regions.items(), 1):
            relative = Path("regions") / f"{i:02d}"
            folder = dest / relative
            folder.mkdir(parents=True)
            save_png(folder / "render.png", crop(rendered, rect))
            if overlay is not None:
                save_png(folder / "overlay.png", crop(overlay, rect))
                if plan:
                    save_png(folder / "contours.png", crop(marked, rect))
            report["region_outputs"].append({"name": name, "directory": relative.as_posix()})
    if baseline is not None:
        previous = pixels(baseline_dest / "render.png")
        if previous.shape != rendered.shape:
            raise ValueError(f"Baseline render size differs for {camera.name}")
        old_mask = previous[:, :, 3] >= 0.5
        if not previous[:, :, 3].any() or (silhouette and (not old_mask.any() or old_mask.all())):
            raise ValueError(f"Invalid baseline frame for {camera.name}")
        report["version_diff"] = {"pixels": difference_scores(rendered, previous, regions)}
        if plan:
            prior = baseline["photo_match"]["contours"]
            report["version_diff"]["contours"] = {
                name: {k: round(row[k] - prior[name][k], 3) for k in ("mean_px", "max_px")}
                for name, row in results.items() if row.get("covered") and prior[name].get("covered")}
        save_pixel_diff(dest / "pixel_diff.png", rendered, previous)
        if silhouette:
            report["version_diff"]["silhouette_iou"] = silhouette_scores(foreground, old_mask, regions)
            save_version_overlay(dest / "version_overlay.png", rendered, previous)
    return report


def main(config, output, baseline_dir=None):
    config, output = Path(config).resolve(), Path(output).resolve()
    views = json.loads(config.read_text(encoding="utf-8"))
    if not isinstance(views, list) or not views:
        raise ValueError("Provide a non-empty JSON array of views")
    groups = evidence_groups(views, config.parent)
    baseline = None
    if baseline_dir is not None:
        baseline_dir = Path(baseline_dir).resolve()
        baseline = json.loads((baseline_dir / "report.json").read_text(encoding="utf-8"))
        if not isinstance(baseline, list) or len(baseline) != len(views):
            raise ValueError("Baseline view count differs")
        if not all(isinstance(entry, dict) for entry in baseline):
            raise ValueError("Baseline report entries must be objects")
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
        dest.mkdir()
        prior = baseline[i - 1] if baseline is not None else None
        prior_dest = baseline_dir / f"{i:02d}" if baseline_dir is not None else None
        reports.append(check(scene, view, config.parent, dest, prior, prior_dest))
    (output / "report.json").write_text(
        json.dumps(reports, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if any("evidence" in row for row in reports):
        (output / "evidence.json").write_text(
            json.dumps(groups, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    failures = [(row["camera"], name) for row in reports
                for name, result in row.get("photo_match", {}).get("edges", {}).items()
                if not result["ok"]]
    unresolved = [(row["camera"], name, result["status"]) for row in reports
                  for name, result in row.get("photo_match", {}).get("contours", {}).items()
                  if result["status"] != "passed"]
    no_plan = [row["camera"] for row in reports if row["photo"] and not row.get("contours")]
    if no_plan:
        print(f"No contour plan, pending visual review: {no_plan}")
    if failures or unresolved:
        raise ValueError(f"Check report.json. Failed edges: {failures}. Unresolved contours: {unresolved}")


if __name__ == "__main__":
    args = sys.argv[sys.argv.index("--") + 1:]
    if len(args) not in (2, 3):
        raise SystemExit("Usage: -- views.json output_dir [baseline_dir]")
    main(*args)
