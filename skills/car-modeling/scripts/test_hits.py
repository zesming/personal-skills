"""Run in a fresh Blender process."""
import sys
import unittest
from pathlib import Path

try:
    import bpy
except ModuleNotFoundError as error:
    raise unittest.SkipTest("Camera tests need Blender") from error

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_views import nearby_meshes


class HitTests(unittest.TestCase):
    def test_two_layers(self):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        sc = bpy.context.scene
        bpy.ops.object.camera_add(location=(0, 0, 8))
        cam = bpy.context.object
        cam.data.type = "ORTHO"
        cam.data.ortho_scale = 10
        for name, x, z, width in [("Roof", 0, 0, 2), ("Wing", -.075, 3, .06)]:
            bpy.ops.mesh.primitive_cube_add(size=1, location=(x, 0, z))
            part = bpy.context.object
            part.name = name
            part.scale = (width, 1, .02)
        bpy.context.view_layer.update()
        deps = bpy.context.evaluated_depsgraph_get()
        def hit(side, x):
            return nearby_meshes(sc, cam.evaluated_get(deps), deps, 200, 200, side,
                                 {"worst_at": [x, 100], "delta_xy_px": [0, 0]})
        self.assertEqual(hit("left", 98), ["Wing", "Roof"])
        self.assertEqual(hit("right", 100), ["Roof", "Wing"])
        self.assertEqual(hit("top", 5), [])
        cam.data.type = "PERSP"
        bpy.context.view_layer.update()
        self.assertIn("Roof", hit("bottom", 100))


if __name__ == "__main__":
    if not unittest.main(argv=[__file__], exit=False).result.wasSuccessful():
        raise RuntimeError("Camera tests failed")
