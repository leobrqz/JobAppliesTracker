#!/usr/bin/env python3
"""Compare baseline and candidate deterministic screenshots pixel-by-pixel.

Usage:
    backend/.venv/Scripts/python.exe packaging/bench/compare_screenshots.py \
        --dir reports/item102/evidence/screenshots \
        --out reports/item102/evidence/screenshot-parity.json
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from PIL import Image, ImageChops


def compare_pair(baseline_path: Path, candidate_path: Path, diff_dir: Path) -> dict:
    base = Image.open(baseline_path).convert("RGB")
    cand = Image.open(candidate_path).convert("RGB")
    result = {
        "baseline": str(baseline_path),
        "candidate": str(candidate_path),
        "baseline_size": list(base.size),
        "candidate_size": list(cand.size),
    }
    if base.size != cand.size:
        # Compare the common intersection and flag the size mismatch.
        width = min(base.width, cand.width)
        height = min(base.height, cand.height)
        base_c = base.crop((0, 0, width, height))
        cand_c = cand.crop((0, 0, width, height))
        result["size_mismatch"] = True
    else:
        base_c, cand_c = base, cand
    diff = ImageChops.difference(base_c, cand_c)
    # Threshold tiny antialiasing differences; count pixels with any channel > 8.
    gray = diff.convert("L")
    mask = gray.point(lambda value: 255 if value > 8 else 0)
    histogram = mask.histogram()
    changed = histogram[255] if len(histogram) > 255 else 0
    total = base_c.width * base_c.height
    bbox = mask.getbbox()
    result.update({
        "changed_pixels": changed,
        "total_pixels": total,
        "changed_percent": round(changed / total * 100, 4) if total else 0.0,
        "diff_bbox": list(bbox) if bbox else None,
        "max_channel_diff": max(diff.getextrema(), key=lambda pair: pair[1])[1] if diff.getextrema() else 0,
    })
    if changed:
        diff_dir.mkdir(parents=True, exist_ok=True)
        name = f"{baseline_path.parent.parent.name.replace(' ', '_')}-{baseline_path.parent.name}-{baseline_path.stem}.diff.png"
        # Amplify differences for manual inspection.
        diff.point(lambda value: min(255, value * 4)).save(diff_dir / name)
        result["diff_image"] = str(diff_dir / name)
    result["parity"] = (not result.get("size_mismatch")) and changed == 0
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dir", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    root = Path(args.dir)
    diff_dir = root / "diffs"
    pairs = []
    for base_file in sorted((root / "baseline").rglob("*.png")):
        relative = base_file.relative_to(root / "baseline")
        cand_file = root / "candidate" / relative
        if not cand_file.is_file():
            pairs.append({"baseline": str(base_file), "candidate": str(cand_file), "parity": False, "error": "missing candidate screenshot"})
            continue
        item = compare_pair(base_file, cand_file, diff_dir)
        item["profile"] = relative.parts[0] if len(relative.parts) > 1 else ""
        item["screen"] = base_file.stem.rsplit("-", 1)[0]
        item["theme"] = base_file.stem.rsplit("-", 1)[-1]
        pairs.append(item)
    summary = {
        "total_pairs": len(pairs),
        "identical": sum(1 for item in pairs if item.get("parity")),
        "different": sum(1 for item in pairs if not item.get("parity")),
        "pairs": pairs,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    for item in pairs:
        status = "OK" if item.get("parity") else f"DIFF {item.get('changed_percent', '?')}% bbox={item.get('diff_bbox')} size={item.get('baseline_size')}->{item.get('candidate_size')}"
        name = f"{item.get('profile','?')}/{item.get('screen','?')}-{item.get('theme','?')}"
        print(f"{name:36s} {status}")
    print(f"Identical pairs: {summary['identical']}/{summary['total_pairs']} -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
