"""Check evaluated Blender meshes named in a JSON configuration."""
import json
import math
import sys
from pathlib import Path

import bmesh
import bpy
from mathutils.bvhtree import BVHTree


def fields(value, allowed, label):
    if not isinstance(value, dict) or set(value) - set(allowed):
        raise ValueError(f"Invalid {label}; expected fields {sorted(allowed)}")


def resolve(names):
    """Select meshes in the current scene and evaluated view layer only."""
    if isinstance(names, str):
        names = [names]
    if not isinstance(names, list) or not names or not all(isinstance(n, str) for n in names):
        raise ValueError("Expected a name or non-empty list of names")
    deps = bpy.context.evaluated_depsgraph_get()
    active = ({obj.as_pointer() for obj in bpy.context.scene.objects}
              & {obj.as_pointer() for obj in bpy.context.view_layer.objects}
              & {obj.original.as_pointer() for obj in deps.objects})
    found = {}
    for name in names:
        obj = bpy.context.scene.objects.get(name)
        if obj is None or obj.type not in {"MESH", "EMPTY"}:
            raise ValueError(f"Missing mesh or empty: {name}")
        candidates = [obj] if obj.type == "MESH" else obj.children_recursive
        meshes = [child for child in candidates
                  if child.type == "MESH" and child.as_pointer() in active]
        if not meshes:
            raise ValueError(f"No active mesh selected: {name}")
        for mesh in meshes:
            if mesh.name in found:
                raise ValueError(f"Mesh selected twice: {mesh.name}")
            found[mesh.name] = mesh
    return [found[name] for name in sorted(found)]


def mesh_data(obj, deps):
    """Copy evaluated triangles and vertices into world space."""
    evaluated = obj.evaluated_get(deps)
    mesh = evaluated.to_mesh()
    if mesh is None:
        raise ValueError(f"No evaluated mesh: {obj.name}")
    try:
        mesh.calc_loop_triangles()
        vertices = [evaluated.matrix_world @ v.co for v in mesh.vertices]
        triangles = [tuple(t.vertices) for t in mesh.loop_triangles]
        if not triangles:
            raise ValueError(f"No faces: {obj.name}")
        return vertices, triangles
    finally:
        evaluated.to_mesh_clear()


def tree(vertices, triangles):
    return BVHTree.FromPolygons(vertices, triangles, all_triangles=True)


def check_mesh(obj, deps, closed, self_intersection, area_epsilon):
    vertices, triangles = mesh_data(obj, deps)
    degenerate = [
        i for i, (a, b, c) in enumerate(triangles)
        if (vertices[b] - vertices[a]).cross(vertices[c] - vertices[a]).length * 0.5 <= area_epsilon
    ]
    result = {"name": obj.name, "triangles": len(triangles),
              "degenerate_triangles": len(degenerate),
              "example_degenerate_triangles": degenerate[:12]}
    if closed:
        evaluated = obj.evaluated_get(deps)
        mesh = evaluated.to_mesh()
        bm = bmesh.new()
        try:
            bm.from_mesh(mesh)
            result["non_manifold_edges"] = sum(not e.is_manifold for e in bm.edges)
            result["non_manifold_vertices"] = sum(not v.is_manifold for v in bm.verts)
            result["inconsistent_edges"] = sum(e.is_manifold and not e.is_contiguous for e in bm.edges)
        finally:
            bm.free()
            evaluated.to_mesh_clear()
    if self_intersection:
        bvh = tree(vertices, triangles)
        crossings = [
            (a, b) for a, b in bvh.overlap(bvh)
            if a < b and not set(triangles[a]).intersection(triangles[b])
        ]
        result["self_intersections"] = len(crossings)
        result["example_triangle_pairs"] = crossings[:12]
    result["ok"] = not any(result.get(key, 0) for key in (
        "degenerate_triangles", "non_manifold_edges", "non_manifold_vertices",
        "inconsistent_edges", "self_intersections",
    ))
    return result


def run(config):
    fields(config, {"objects", "area_epsilon"}, "geometry config")
    epsilon = config.get("area_epsilon", 1e-12)
    if isinstance(epsilon, bool) or not isinstance(epsilon, (int, float)) or not math.isfinite(epsilon) or epsilon < 0:
        raise ValueError("area_epsilon must be a finite nonnegative number")
    items = config.get("objects")
    if not isinstance(items, list) or not items:
        raise ValueError("objects must be a non-empty list")
    deps = bpy.context.evaluated_depsgraph_get()
    results, seen = [], set()
    for item in items:
        if isinstance(item, str):
            item = {"name": item}
        fields(item, {"name", "closed", "self_intersection"}, "object check")
        for key in ("closed", "self_intersection"):
            if not isinstance(item.get(key, False), bool):
                raise ValueError(f"{key} must be a boolean")
        for obj in resolve(item.get("name")):
            if obj.name in seen:
                raise ValueError(f"Mesh checked twice: {obj.name}")
            seen.add(obj.name)
            results.append(check_mesh(obj, deps, item.get("closed", False),
                                      item.get("self_intersection", False), epsilon))
    return {"ok": all(r["ok"] for r in results), "meshes": results}


def cli(run_check):
    args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    if len(args) != 1:
        raise ValueError("Expected -- config.json")
    result = run_check(json.loads(Path(args[0]).read_text(encoding="utf-8")))
    print(json.dumps(result, ensure_ascii=False, indent=2), flush=True)
    if not result["ok"]:
        raise RuntimeError("Check failed; see JSON report above")


if __name__ == "__main__":
    cli(run)
