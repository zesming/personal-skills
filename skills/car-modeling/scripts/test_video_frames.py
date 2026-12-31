"""Run with PyAV and Pillow: python scripts/test_video_frames.py."""
import json
import unittest
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory

try:
    import av
    from PIL import Image
except ModuleNotFoundError as error:
    raise unittest.SkipTest("Video tests need PyAV and Pillow") from error

from video_frames import extract


class VideoTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.clip = self.root / "orbit.mp4"
        with av.open(str(self.clip), "w") as output:
            stream = output.add_stream("mpeg4", rate=25)
            codec = stream.codec_context
            codec.width, codec.height, codec.pix_fmt = 96, 64, "yuv420p"
            stream.set_display_rotation(90)
            image = Image.new("RGB", (96, 64), "blue")
            image.paste("red", (0, 0, 48, 64))
            for tick in [10, 12, 15, 21]:
                frame = av.VideoFrame.from_image(image)
                frame.pts, frame.time_base = tick, Fraction(1, 25)
                output.mux(stream.encode(frame))
            output.mux(stream.encode())

    def test_index_and_extract_follow_presentation_times_and_rotation(self):
        index = self.root / "index"
        rows = extract(self.clip, index, "model", every=0.1)
        self.assertEqual([r["evidence"]["time_s"] for r in rows], [0, 0.2, 0.44])
        self.assertTrue((index / rows[0]["sheet"]).is_file())
        dest = self.root / "selected"
        shots = extract(self.clip, dest, "model", times=[0.2, 0.04, 0.06])
        self.assertEqual([r["evidence"]["time_s"] for r in shots], [0.08, 0.2])
        self.assertEqual(shots[1]["evidence"], rows[1]["evidence"])
        self.assertEqual(json.loads((dest / "frames.json").read_text()), shots)
        with Image.open(dest / shots[0]["photo"]) as im:
            self.assertEqual(im.size, (64, 96))
            self.assertGreater(im.getpixel((32, 12))[2], 200)

    def test_invalid_range_leaves_no_partial_results_or_overwrites(self):
        dest = self.root / "selected"
        with self.assertRaises(ValueError):
            extract(self.clip, dest, "real", times=[0, 1])
        self.assertFalse(list(dest.iterdir()))
        extract(self.clip, dest, "real", times=[0])
        with self.assertRaises(FileExistsError):
            extract(self.clip, dest, "real", times=[0.2])


if __name__ == "__main__":
    unittest.main()
