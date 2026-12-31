"""Probe a duct in a Blender assembly using an exterior point, internal path and target."""
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_geometry import cli, fields, mesh_data, resolve, tree


def number(x):
    return type(x) in (float, int) and math.isfinite(x)


def point(x):
    if not isinstance(x, list) or len(x) != 3 or not all(map(number, x)):
        raise ValueError("Expected a finite world-space point [x, y, z]")
    return Vector(x)


def run(config):
    fields(config, {"path", "walls", "target", "reach", "max_radius", "max_step"}, "duct")
    path = config.get("path")
    if not isinstance(path, list) or len(path) < 3:
        raise ValueError("Provide an exterior point and at least two interior points")
    path = [point(p) for p in path]
    reach, radius = config.get("reach"), config.get("max_radius")
    if not all(number(d) and d > 0 for d in (reach, radius)):
        raise ValueError("reach and max_radius must be positive")
    step = config.get("max_step", radius / 4)
    if not number(step) or step <= 0:
        raise ValueError("max_step must be positive")
    segments = [b - a for a, b in zip(path, path[1:])]
    if any(s.length < 1e-8 for s in segments):
        raise ValueError("Repeated consecutive path points")
    walls, target = ({o.name for o in resolve(config.get(key))} for key in ("walls", "target"))
    if walls & target:
        raise ValueError("Walls and target must be distinct")
    # Include obstructions outside the two named selections.
    deps = bpy.context.evaluated_depsgraph_get()
    limit = path + [path[-1] + segments[-1].normalized() * reach]
    bounds = [(min(axis) - radius, max(axis) + radius) for axis in zip(*limit)]
    def render_members(layer):
        if layer.exclude or layer.collection.hide_render:
            return
        yield from layer.collection.objects
        for child in layer.children:
            yield from render_members(child)

    members = {obj.name for obj in render_members(bpy.context.view_layer.layer_collection)}
    trees = {}
    for obj in deps.objects:
        if obj.type != "MESH" or obj.hide_render or obj.name not in members or not obj.data.polygons:
            continue
        corners = [obj.matrix_world @ Vector(p) for p in obj.bound_box]
        if any(max(axis) < lo or min(axis) > hi for axis, (lo, hi) in zip(zip(*corners), bounds)):
            continue
        trees[obj.name] = tree(*mesh_data(obj.original, deps))

    failures = []

    def probe(p, direction, length, expected, kind, index):
        nearest, hit = length, None
        for name, mesh in trees.items():
            distance = mesh.ray_cast(p, direction, nearest)[3]
            if distance is not None:
                nearest, hit = distance, name
        if hit not in expected:
            failures.append(dict(check=kind, index=index, origin=list(p), direction=list(direction),
                                 hit=hit, distance=nearest if hit else None))
        return hit

    def section(p, tangent, index):
        u = tangent.orthogonal().normalized()
        v = tangent.cross(u)
        for n in range(8):
            angle = n * math.tau / 8
            probe(p, u * math.cos(angle) + v * math.sin(angle),
                  radius, walls, "wall", index)

    samples = 0
    for i, s in enumerate(segments):
        tangent = s.normalized()
        probe(path[i], tangent, s.length, {None}, "blocked", i)
        if i:
            # Sample each interior span, including its midpoint even for short spans.
            count = 2 * max(1, math.ceil(s.length / (2 * step)))
            for part in range(1, count):
                section(path[i] + s * (part / count), tangent, i)
            samples += count - 1
        if i + 1 < len(segments):
            tangent += segments[i + 1].normalized()
            if tangent.length < 1e-6:
                raise ValueError("Path reverses at a single point")
            tangent.normalize()
        section(path[i + 1], tangent, i + 1)
        samples += 1
    hit = probe(path[-1], segments[-1].normalized(), reach, target, "target", len(path) - 1)
    return dict(ok=not failures, segments=len(segments), wall_probes=8 * samples,
                outlet_hit=hit, failures=failures)


if __name__ == "__main__":
    cli(run)
