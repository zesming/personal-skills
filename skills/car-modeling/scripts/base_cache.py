"""Store packed, neutral vehicle masters by exact variant and immutable revision."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import tempfile


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def key(value):
    if not isinstance(value, str) or not re.fullmatch(r"[\w-][\w.-]*", value):
        raise ValueError("Use a single vehicle or revision identifier")
    return value


def filled(value):
    return isinstance(value, str) and bool(value.strip())


def validate(record):
    key(record["vehicle"])
    key(record["revision"])
    if record["state"] not in ("candidate", "verified"):
        raise ValueError("Unknown validation state")
    if not all(filled(record[k]) for k in ("variant", "changes")):
        raise ValueError("Describe the variant and changes")
    sources = record["sources"]
    if not isinstance(sources, list) or not sources or not all(
        isinstance(row, dict) and all(filled(row[k]) for k in ("source", "author", "license"))
        for row in sources
    ):
        raise ValueError("Record the original sources, authors and terms")
    dims = record["dimensions_mm"]
    if not isinstance(dims, dict) or not dims or not all(
        type(v) in (int, float) and math.isfinite(v) and v > 0 for v in dims.values()
    ):
        raise ValueError("Provide positive dimensions in mm")
    items = record["open_items"]
    if not isinstance(items, list) or not all(filled(i) for i in items):
        raise ValueError("open_items must be a list of notes")
    checks = record["checks"]
    required = {"white", "assembly", "reopen", "independent"}
    if not isinstance(checks, dict) or set(checks) != required:
        raise ValueError("Record all four checks")
    for check in checks.values():
        if (not isinstance(check, dict) or not filled(check.get("evidence"))
                or check.get("status") not in ("passed", "failed", "pending")):
            raise ValueError("Each check needs a status and evidence")
    if record["state"] == "verified" and (items or any(
            c["status"] != "passed" for c in checks.values())):
        raise ValueError("Unresolved items require candidate status")


def store(root, model, record):
    validate(record)
    folder = root / record["vehicle"]
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / record["revision"]
    if dest.exists():
        raise FileExistsError(dest)
    if not model.is_file() or not model.stat().st_size:
        raise ValueError("Expected a nonempty source file")
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        staged = Path(tmp) / "entry"
        staged.mkdir()
        target = staged / key("neutral" + model.suffix.lower())
        shutil.copyfile(model, target)
        data = dict(record, file=target.name, sha256=digest(target))
        (staged / "record.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                                             encoding="utf-8")
        staged.rename(dest)
    return dest


def entries(root, vehicle):
    for meta in sorted((root / key(vehicle)).glob("*/record.json")):
        row = json.loads(meta.read_text(encoding="utf-8"))
        validate(row)
        model = meta.parent / key(row["file"])
        if (row["vehicle"] != vehicle or row["revision"] != meta.parent.name
                or digest(model) != row["sha256"]):
            raise ValueError(f"Check cached file and identity at {meta}")
        yield dict(row, path=str(model))


if __name__ == "__main__":
    root = Path(os.environ.get("CAR_MODEL_BASES", "~/.local/share/car-modeling/bases")).expanduser()
    cli = argparse.ArgumentParser(description=__doc__)
    modes = cli.add_subparsers(dest="mode", required=True)
    modes.add_parser("list").add_argument("vehicle")
    save = modes.add_parser("store")
    save.add_argument("model", type=Path)
    save.add_argument("record", type=Path)
    args = cli.parse_args()
    if args.mode == "store":
        print(store(root, args.model, json.loads(args.record.read_text(encoding="utf-8"))))
    else:
        print(json.dumps(list(entries(root, args.vehicle)), ensure_ascii=False, indent=2))
