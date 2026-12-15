#!/usr/bin/env python3
"""Render checked-in Mermaid sources to mobile-friendly PNGs; validate Markdown links."""
import argparse
import concurrent.futures
import re
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "docs" / "diagrams"
SOURCES = BASE / "sources"
IMAGES = BASE / "images"
PNG_HEADER = b"\x89PNG\r\n\x1a\n"


def markdown_files():
    tracked = subprocess.check_output(["git", "ls-files", "-z", "--", "*.md"], cwd=ROOT)
    return [ROOT / p.decode("utf-8") for p in tracked.split(b"\0") if p]


def links_and_inline_blocks(path):
    active = None
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        fence = re.match(r"^ {0,3}([~\x60]{3,})(.*)$", line)
        if fence:
            marker, info = fence.groups()
            if len(set(marker)) == 1:
                if active is None:
                    if info.strip().lower() == "mermaid":
                        raise ValueError(f"{path.relative_to(ROOT)}:{number}: move Mermaid source to docs/diagrams/sources")
                    active = marker
                elif marker[0] == active[0] and len(marker) >= len(active) and not info.strip():
                    active = None
                continue
        if active is not None:
            continue
        for match in re.finditer(r"(!?)\[[^\]\n]*\]\(([^)\s]+)\)", line):
            image, target = match.groups()
            if "://" in target or target.startswith(("#", "mailto:")):
                continue
            yield bool(image), (path.parent / unquote(target.split("#", 1)[0])).resolve()


def validate_links(pairs):
    sources = set(pairs)
    images = set(pairs.values())
    found_src, found_img = set(), set()
    for path in markdown_files():
        for image, target in links_and_inline_blocks(path):
            if target.is_relative_to(SOURCES) and target.suffix == ".mmd":
                if target not in sources:
                    raise ValueError(f"{path.relative_to(ROOT)}: missing source {target.relative_to(ROOT)}")
                if not image:
                    found_src.add(target)
            if target.is_relative_to(IMAGES) and target.suffix == ".png":
                if target not in images:
                    raise ValueError(f"{path.relative_to(ROOT)}: image has no source {target.relative_to(ROOT)}")
                if image:
                    found_img.add(target)
    missing = (sources - found_src) | (images - found_img)
    if missing:
        raise ValueError("Unlinked source or image: " + ", ".join(str(p.relative_to(ROOT)) for p in sorted(missing)))


def render(source, output, staging):
    relative = output.relative_to(IMAGES)
    staged = staging / relative
    staged.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        ["mmdc", "-i", str(source), "-o", str(staged),
         "-c", str(BASE / "mermaid-config.json"),
         "-p", str(BASE / "puppeteer-config.json"),
         "-b", "white", "-w", "1600", "-s", "2"],
        cwd=ROOT, text=True, capture_output=True, timeout=180,
    )
    if proc.returncode:
        raise RuntimeError(f"{source.relative_to(ROOT)}:\n{proc.stdout}\n{proc.stderr}")
    if not staged.exists():
        raise RuntimeError(f"Missing output for {source.relative_to(ROOT)}")
    with staged.open("rb") as f:
        if f.read(8) != PNG_HEADER:
            raise RuntimeError(f"Invalid PNG for {source.relative_to(ROOT)}")
    return staged, output


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--jobs", type=int, default=2)
    parser.add_argument("--check-links", action="store_true", help="validate source/image links without rendering")
    args = parser.parse_args()
    pairs = {p.resolve(): (IMAGES / p.relative_to(SOURCES).with_suffix(".png")).resolve()
             for p in sorted(SOURCES.rglob("*.mmd"))}
    if not pairs:
        raise SystemExit("No Mermaid sources found.")
    validate_links(pairs)
    print(f"Validated source/image links for {len(pairs)} Mermaid diagrams.", flush=True)
    if args.check_links:
        return
    IMAGES.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="mermaid-render-") as directory:
        staging = Path(directory)
        failures, results = [], []
        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, min(args.jobs, 4))) as pool:
            futures = {pool.submit(render, source, image, staging): source for source, image in pairs.items()}
            for future in concurrent.futures.as_completed(futures):
                try:
                    results.append(future.result())
                    print(f"Rendered {futures[future].relative_to(ROOT)}", flush=True)
                except Exception as exc:
                    failures.append(f"{futures[future].relative_to(ROOT)}: {exc}")
        if failures:
            raise SystemExit("Rendering failed (no image updates applied):\n" + "\n".join(failures))
        for staged, output in results:
            output.parent.mkdir(parents=True, exist_ok=True)
            data = staged.read_bytes()
            if not output.exists() or output.read_bytes() != data:
                output.write_bytes(data)
        for orphan in IMAGES.rglob("*.png"):
            if orphan.resolve() not in pairs.values():
                orphan.unlink()
    print(f"Rendered and validated {len(pairs)} PNG images.", flush=True)


if __name__ == "__main__":
    main()
