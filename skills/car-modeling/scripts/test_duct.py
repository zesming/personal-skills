"""Run with Blender --background --factory-startup --python-exit-code 1 -P scripts/test_duct.py."""
import sys
import unittest
from pathlib import Path

try:
    import bpy
except ModuleNotFoundError as error:
    raise unittest.SkipTest("Duct tests need Blender") from error

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_duct import run


class DuctTests(unittest.TestCase):
    def setUp(self):
        self.parts = []
        for y, z, size in [(1, 0, (2, .1, 1)), (-1, 0, (2, .1, 1)),
                           (0, 1, (2, 1, .1)), (0, -1, (2, 1, .1))]:
            self.box((0, y, z), size)
        walls = [o.name for o in self.parts]
        target = self.box((2.5, 0, 0), (.1, .5, .5))
        self.plan = dict(path=[[-3, 0, 0], [-1, 0, 0], [1, 0, 0]], walls=walls,
                         target=target.name, max_radius=2, reach=2)

    def box(self, loc, scale):
        bpy.ops.mesh.primitive_cube_add(location=(loc[0] + 30, loc[1], loc[2]))
        obj = bpy.context.object
        obj.scale = scale
        self.parts.append(obj)
        return obj

    def tearDown(self):
        for obj in self.parts:
            bpy.data.objects.remove(obj, do_unlink=True)

    def check(self):
        bpy.context.view_layer.update()
        return run(dict(self.plan, path=[[x + 30, y, z] for x, y, z in self.plan["path"]]))

    def test_clear(self):
        self.assertTrue(self.check()["ok"])

    def test_wrong_destination(self):
        other = self.box((2.2, 0, 0), (.05, .5, .5))
        result = self.check()
        self.assertFalse(result["ok"])
        self.assertEqual(result["outlet_hit"], other.name)

    def test_missing_wall(self):
        self.parts[0].hide_render = True
        self.assertIn("wall", [f["check"] for f in self.check()["failures"]])

    def test_missing_midsection(self):
        for wall in self.parts[:4]:
            wall.scale.x = .15
            wall.location.x -= 1
            other = wall.copy()
            bpy.context.scene.collection.objects.link(other)
            other.location.x += 2
            self.parts.append(other)
            self.plan["walls"].append(other.name)
        self.assertIn("wall", [f["check"] for f in self.check()["failures"]])

    def test_non_rendering_collection(self):
        hidden = bpy.data.collections.new("Non-rendering")
        bpy.context.scene.collection.children.link(hidden)
        self.addCleanup(bpy.data.collections.remove, hidden)
        hidden.hide_render = True
        plate = self.box((0, 0, 0), (.01, 1, 1))
        hidden.objects.link(plate)
        for col in list(plate.users_collection):
            if col != hidden:
                col.objects.unlink(plate)
        self.assertTrue(self.check()["ok"])

    def test_obstruction(self):
        self.box((0, 0, 0), (.01, 1, 1))
        self.assertIn("blocked", [f["check"] for f in self.check()["failures"]])


if __name__ == "__main__":
    if not unittest.main(argv=[__file__], exit=False).result.wasSuccessful():
        raise RuntimeError("Duct tests failed")
