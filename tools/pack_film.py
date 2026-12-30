# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow>=11"]
# ///
"""Packs numbered PNG files into the film shown while away.

uv run tools/pack_film.py FOLDER OUT.film [--colours 64] [--fps 24]

All files must have the same size and the same set of at most 256 colours. Fewer colours make a smaller film. With a set of
its own for each frame, the same area would flicker.
"""
import argparse
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from munkin import film  # noqa: E402

Colour = tuple[int, int, int]


def fewer(counts: Counter[int], colours: list[Colour], wanted: int) -> dict[int, int]:
    """Which colour stands for which. Merges the two that differ least, and keeps the one used more just as it is."""
    # The root, so that a small bright thing is not given up for the shades of a large one
    weight = {index: counts[index] ** 0.5 for index in range(len(colours)) if counts[index]}
    stands_for = {index: index for index in range(len(colours))}
    while len(weight) > wanted:
        _, gone, kept = min((min(weight[a], weight[b]) * sum((p - q) ** 2 for p, q in zip(colours[a], colours[b], strict=True)),
                             *sorted((a, b), key=weight.get)) for a in weight for b in weight if a < b)
        weight[kept] += weight.pop(gone)
        stands_for = {index: kept if now == gone else now for index, now in stands_for.items()}
    return stands_for


def frame(path: Path, table: bytes) -> bytes:
    return Image.open(path).tobytes().translate(table)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--colours", type=int, default=64)
    parser.add_argument("--fps", type=int, default=24)
    given = parser.parse_args()
    paths = sorted(given.folder.glob("*.png"))
    images = [Image.open(path) for path in paths]
    first = images[0]
    if any(i.mode != "P" or i.size != first.size or i.getpalette() != first.getpalette() for i in images):
        sys.exit("The files do not have the same size and set of colours")
    raw = first.getpalette()
    colours = [tuple(raw[at:at + 3]) for at in range(0, len(raw), 3)]
    counts: Counter[int] = Counter()
    for image in images[::max(1, len(images) // 100)]:
        counts.update({index: count for count, index in image.getcolors()})
    stands_for = fewer(counts, colours, given.colours)
    kept = sorted(set(stands_for.values()) & set(counts))
    # A colour that no sample had goes to the nearest one
    near = {i: min(kept, key=lambda k: sum((p - q) ** 2 for p, q in zip(colours[i], colours[k], strict=True))) for i in range(len(colours))}
    place = {i: kept.index(stands_for[i] if stands_for[i] in kept else near[i]) for i in range(len(colours))}
    table = bytes(place.get(index, 0) for index in range(256))
    with ProcessPoolExecutor() as pool:
        frames = list(pool.map(partial(frame, table=table), paths, chunksize=16))
        film.save(given.out, *first.size, given.fps, bytes(p for index in kept for p in colours[index]), frames, pool.map)
    print(f"{len(frames)} frames, {len(kept)} colours, {given.out.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
