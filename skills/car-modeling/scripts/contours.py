"""Photo-space contour checks. Coordinates start at the top left."""
import math

import numpy as np


def validate(plan, w, h, silhouette):
    if not isinstance(plan, dict):
        raise ValueError("contours must map names to checks or null")
    for name, spec in plan.items():
        if not name.strip():
            raise ValueError("Empty contour name")
        if spec is None:  # Declared but not yet measurable.
            continue
        keys = {"reference", "tolerance"}
        if not isinstance(spec, dict) or set(spec) not in (keys | {"side"}, keys | {"object", "vertices"}):
            raise ValueError(f"{name}: specify side or object and vertices")
        limit, points = spec["tolerance"], spec["reference"]
        if type(limit) not in (int, float) or not math.isfinite(limit) or limit < 0:
            raise ValueError(f"{name}: invalid tolerance")
        if (not isinstance(points, list) or len(points) < 2 or
                not all(isinstance(p, list) and len(p) == 2 and
                        all(type(x) is int and 0 <= x < n for x, n in zip(p, (w, h))) for p in points)
                or any(a == b for a, b in zip(points, points[1:]))):
            raise ValueError(f"{name}: expected distinct consecutive pixel coordinates")
        if "side" in spec:
            side = spec["side"]
            if not silhouette or side not in ("left", "right", "top", "bottom"):
                raise ValueError(f"{name}: invalid silhouette side or silhouette disabled")
            axis = 1 if side in ("left", "right") else 0
            if any(a[axis] >= b[axis] for a, b in zip(points, points[1:])):
                raise ValueError(f"{name}: order by increasing {'xy'[axis]}, split at reversals")
        else:
            ids = spec["vertices"]
            if (not isinstance(spec["object"], str) or not spec["object"].strip()
                    or not isinstance(ids, list) or len(ids) < 2
                    or not all(type(i) is int and i >= 0 for i in ids)
                    or any(a == b for a, b in zip(ids, ids[1:]))
                    or (ids[0] == ids[-1]) != (points[0] == points[-1])):
                raise ValueError(f"{name}: invalid vertex path or inconsistent closure")


def scan(mask, side, points):
    """Interpolate the guide and sample the first foreground on every row/column."""
    horizontal = side in ("left", "right")
    lines = mask[::-1]  # Blender's first row is the bottom one.
    if not horizontal:
        lines = lines.T
    if horizontal:
        points = points[:, ::-1]
    stations = np.arange(points[0, 0], points[-1, 0] + 1, dtype=int)
    ref = np.column_stack((stations, np.interp(stations, *points.T)))
    actual = ref.copy()
    for row, s in zip(actual, stations):
        hits = np.flatnonzero(lines[s])
        row[1] = hits[-1 if side in ("right", "bottom") else 0] if hits.size else np.nan
    return (ref[:, ::-1], actual[:, ::-1]) if horizontal else (ref, actual)


def resample(path):
    """Take samples at most one pixel apart, including the ends of open paths."""
    parts = [np.linspace(a, b, math.ceil(np.linalg.norm(a - b)), endpoint=False)
             for a, b in zip(path, path[1:])]
    if not np.array_equal(path[0], path[-1]):
        parts.append(path[-1:])
    return np.vstack(parts)


def nearest(points, path):
    # Exact point-to-segment distances, in batches to bound temporary memory.
    vec = np.diff(path, axis=0)
    denom = np.maximum((vec * vec).sum(axis=1), 1e-15)
    out = np.empty_like(points)
    step = max(1, 65536 // len(vec))
    for i in range(0, len(points), step):
        delta = points[i:i + step, None, :] - path[:-1]
        t = ((delta * vec).sum(axis=2) / denom).clip(0, 1)
        error = delta - t[:, :, None] * vec
        j = (error * error).sum(axis=2).argmin(axis=1)
        out[i:i + step] = path[j] + vec[j] * t[np.arange(len(j)), j, None]
    return out


def pair(ref, model):
    # Also sample the model, so a spur between reference points cannot disappear.
    a, b = resample(ref), resample(model)
    return np.vstack((a, nearest(b, ref))), np.vstack((nearest(a, model), b)), len(a)


def longest_run(ref, delta):
    """Longest ordered stretch with the same dominant signed displacement."""
    best = None
    last = None
    for i, (dx, dy) in enumerate(delta):
        value, axis = (dx, "x") if abs(dx) >= abs(dy) else (dy, "y")
        if not math.isfinite(value) or abs(value) < 0.5:
            last = None
            continue
        direction = axis + ("+" if value > 0 else "-")
        if direction != last:
            start, last = i, direction
        length = i - start + 1
        if best is None or length > best["samples"]:
            best = dict(direction=direction, start=ref[start].tolist(), end=ref[i].tolist(), samples=length)
    return best


def score(ref, model, count, tolerance):
    delta = model - ref
    dist = np.linalg.norm(delta, axis=1)
    hits = np.isfinite(dist)
    n = int(hits.sum())
    result = dict(samples=len(dist), measured=n, covered=n == len(dist) and n > 0,
                  status="pending", tolerance_px=tolerance)
    if not result["covered"]:
        result["first_missing"] = ref[~hits][0].tolist() if len(ref) else None
    if n:
        i = int(np.nanargmax(dist))
        result.update(mean_px=round(float(dist[hits].mean()), 3),
                      max_px=round(float(dist[i]), 3), worst_at=ref[i].round(2).tolist(),
                      delta_xy_px=delta[i].round(2).tolist(),
                      longest_run=longest_run(ref[:count], delta[:count]))
        if dist[i] > tolerance:
            result["status"] = "failed"
        elif result["covered"]:
            result["status"] = "passed"
    return result


def coverage(results):
    """Pass applies only to explicitly planned contours, never to a whole view."""
    groups = {key: [name for name, row in results.items() if row["status"] == key]
              for key in ("passed", "failed", "pending")}
    groups["planned"] = list(results)
    groups["measured"] = [name for name, row in results.items() if row.get("measured")]
    groups["covered"] = [name for name, row in results.items() if row.get("covered")]
    groups["status"] = ("failed" if groups["failed"] else
                        "pending" if not results or groups["pending"] else "passed")
    return groups
