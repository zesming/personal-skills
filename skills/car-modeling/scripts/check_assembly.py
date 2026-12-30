"""Check configured mesh surface pairs at rest and along world-space translations."""
import math
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_geometry import cli, fields, mesh_data, resolve, tree

import bpy
from mathutils import Vector


def run(config):
    fields(config, {"groups", "pairs", "moves"}, "assembly config")
    names = config.get("groups")
    pairs = config.get("pairs")
    moves = config.get("moves", [])
    if not isinstance(names, dict) or not names:
        raise ValueError("groups must be a non-empty name-to-selection map")
    if not isinstance(pairs, list) or not pairs or not isinstance(moves, list):
        raise ValueError("pairs must be non-empty and moves must be a list")

    groups, owners = {}, {}
    for group, selection in names.items():
        groups[group] = resolve(selection)
        for obj in groups[group]:
            if obj.name in owners:
                raise ValueError(f"Mesh belongs to two groups: {obj.name}")
            owners[obj.name] = group

    checked, seen = [], set()
    for pair in pairs:
        fields(pair, {"a", "b", "allow_initial"}, "pair")
        a, b = pair.get("a"), pair.get("b")
        if not isinstance(a, str) or not isinstance(b, str) or a not in groups or b not in groups or a == b:
            raise ValueError(f"Expected two different groups: {pair}")
        key = frozenset((a, b))
        if key in seen:
            raise ValueError(f"Pair repeated: {a}, {b}")
        seen.add(key)
        allow = pair.get("allow_initial", False)
        if not isinstance(allow, bool):
            raise ValueError("allow_initial must be a boolean")
        checked.append((a, b, allow))

    translations = []
    for move in moves:
        fields(move, {"group", "offset", "steps"}, "move")
        group, offset, steps = move.get("group"), move.get("offset"), move.get("steps")
        if not isinstance(group, str) or group not in groups:
            raise ValueError(f"Unknown move group: {group}")
        if (not isinstance(offset, list) or len(offset) != 3
                or any(isinstance(v, bool) or not isinstance(v, (int, float))
                       or not math.isfinite(v) for v in offset) or not any(offset)):
            raise ValueError("offset must contain three finite world coordinates and be nonzero")
        if isinstance(steps, bool) or not isinstance(steps, int) or steps < 1:
            raise ValueError("steps must be a positive integer")
        if not any(group in (a, b) for a, b, _ in checked):
            raise ValueError(f"Move group has no checked pair: {group}")
        translations.append((group, Vector(offset), steps))

    deps = bpy.context.evaluated_depsgraph_get()
    data = {obj.name: mesh_data(obj, deps) for objs in groups.values() for obj in objs}
    base = {name: tree(*geometry) for name, geometry in data.items()}

    def collision(a, b, trees):
        for left in groups[a]:
            for right in groups[b]:
                if trees[left.name].overlap(trees[right.name]):
                    return [left.name, right.name]
        return None

    failures, initial_contacts = [], []
    for a, b, allow in checked:
        hit = collision(a, b, base)
        if hit:
            entry = {"pair": [a, b], "meshes": hit, "fraction": 0}
            (initial_contacts if allow else failures).append(entry)

    for index, (group, offset, steps) in enumerate(translations):
        relevant = [(a, b) for a, b, _ in checked if group in (a, b)]
        remaining = set(relevant)
        for step in range(1, steps + 1):
            if not remaining:
                break
            shift = offset * (step / steps)
            trees = base.copy()
            for obj in groups[group]:
                vertices, triangles = data[obj.name]
                trees[obj.name] = tree([v + shift for v in vertices], triangles)
            for a, b in relevant:
                if (a, b) not in remaining:
                    continue
                hit = collision(a, b, trees)
                if hit:
                    failures.append({"pair": [a, b], "meshes": hit, "move": index,
                                     "fraction": step / steps})
                    remaining.remove((a, b))

    return {"ok": not failures, "initial_contacts": initial_contacts, "failures": failures}


if __name__ == "__main__":
    cli(run)
