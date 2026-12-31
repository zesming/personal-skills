"""Index a clip by presentation time, then extract selected full-resolution frames."""
import argparse
import json
import math
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory

import av
from PIL import Image, ImageDraw

COLS, ROWS = 4, 5
WIDTH, HEIGHT = 360, 240


def sample(stream, frames, every, times):
    """Use timestamps relative to the first displayed frame, including for VFR."""
    origin = None
    interval = Fraction(str(every))
    targets = iter(sorted(set(times or [])))
    target = next(targets, 0)
    for frame in frames:
        if frame.pts is None:
            raise ValueError("Missing video presentation timestamp")
        stamp = frame.pts * frame.time_base
        if origin is None:
            origin = stamp
        elapsed = stamp - origin
        seconds = round(float(elapsed), 6)
        if (seconds if times else elapsed) < target:
            continue
        rotation = frame.rotation
        if rotation % 90:
            raise ValueError("Correct non-right-angle rotation before sampling")
        image = frame.to_image()
        aspect = stream.sample_aspect_ratio
        if aspect and aspect != 1:
            image = image.resize((round(image.width * aspect), image.height))
        if rotation:
            image = image.rotate(rotation, expand=True)
        yield seconds, image
        if times:
            while target is not None and target <= seconds:
                target = next(targets, None)
            if target is None:
                return
        else:
            target = (elapsed // interval + 1) * interval
    if origin is None or times:
        raise ValueError(f"No video frame at or after {target:g} s")


def extract(path, output, subject, every=2, times=None):
    output.mkdir(parents=True, exist_ok=True)
    if any(output.iterdir()):
        raise FileExistsError(f"Use an empty directory: {output}")
    with TemporaryDirectory(dir=output) as staging:
        work = Path(staging)
        records = write_frames(path, work, subject, every, times)
        for file in work.iterdir():
            file.replace(output / file.name)
    return records


def write_frames(path, output, subject, every, times):
    records = []
    with av.open(str(path)) as media:
        if not media.streams.video:
            raise ValueError("No video stream")
        stream = media.streams.video[0]
        stream.codec_context.thread_type = "AUTO"
        frames = sample(stream, media.decode(stream), every, times)
        for i, (time, image) in enumerate(frames):
            row = {"evidence": {"source": path.name, "subject": subject, "time_s": time}}
            if times:
                row["photo"] = f"frame-{i + 1:04}.png"
                image.save(output / row["photo"])
            else:
                page, tile = divmod(i, COLS * ROWS)
                row["sheet"] = f"sheet-{page + 1:03}.jpg"
                if tile == 0:
                    sheet = Image.new("RGB", (COLS * WIDTH, ROWS * HEIGHT), "#16191e")
                image.thumbnail((WIDTH - 4, HEIGHT - 25))
                x, y = tile % COLS * WIDTH, tile // COLS * HEIGHT
                sheet.paste(image, (x + (WIDTH - image.width) // 2, y + 22))
                ImageDraw.Draw(sheet).text((x + 6, y + 4), f"{time:.6f} s", fill="white")
                if tile == COLS * ROWS - 1:
                    sheet.save(output / row["sheet"], quality=90)
            records.append(row)
    if not times and len(records) % (COLS * ROWS):
        sheet.crop((0, 0, sheet.width, y + HEIGHT)).save(output / row["sheet"], quality=90)
    index = json.dumps(records, ensure_ascii=False, indent=2)
    (output / "frames.json").write_text(index + "\n", encoding="utf-8")
    return records


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--subject", choices=("real", "model", "render"), required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--every", type=float, default=2, help="Contact sheet interval in seconds")
    mode.add_argument("--at", nargs="+", type=float, help="Extract first frame at or after each second")
    args = parser.parse_args()
    if not math.isfinite(args.every) or args.every <= 0:
        parser.error("--every must be positive and finite")
    if any(not math.isfinite(t) or t < 0 for t in args.at or []):
        parser.error("--at expects finite, nonnegative timestamps in seconds")
    try:
        result = extract(args.video, args.output, args.subject, args.every, args.at)
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(f"{len(result)} frames indexed in {args.output / 'frames.json'}")
