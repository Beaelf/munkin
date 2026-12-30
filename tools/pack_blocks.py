# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow>=11", "numpy>=2"]
# ///
"""Makes the block versions of the film shown while away, for each width one with 2 x 2 and one with 2 x 3 blocks
in a character.

uv run tools/pack_blocks.py src/munkin/away.film src/munkin/blocks

Every block takes the colour that covers most of it, but a line wins as soon as it covers a part: otherwise outlines would
fall to pieces.
"""
import argparse
import io
import sys
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from munkin import film  # noqa: E402

WIDTHS = (80, 112, 144, 176, 208, 240)
# Every second frame
STEP = 2
INK, DARK = "#26262c", 90
# How much of a block a line has to cover, by the rows of blocks in a character
INK_SHARE = {2: 0.3, 3: 0.33}
# Few colours, as in pixel art. The paper comes first
COLOURS = ("#faf7f0", INK, "#84a3be", "#b8cad7", "#dae0e1", "#c7a47e", "#decaa2", "#f2c143", "#f3d474", "#989896", "#ffffff")
rgb = lambda colour: [int(colour[at:at + 2], 16) for at in (1, 3, 5)]  # noqa: E731


def shrink(picture: np.ndarray, wide: int, high: int) -> np.ndarray:
    old_down, old_across = picture.shape
    across, down = wide * 2, round(wide * old_down / old_across / 2) * high
    at = (np.arange(old_down) * down // old_down)[:, None] * across + np.arange(old_across) * across // old_across
    counts = np.bincount((at * len(COLOURS) + picture).ravel(), minlength=across * down * len(COLOURS)).reshape(-1, len(COLOURS))
    is_line = counts[:, 1] > INK_SHARE[high] * counts.sum(1)
    counts[:, 1] = 0
    return np.where(is_line, 1, counts.argmax(1)).reshape(down, across)


def two_colours(blocks: np.ndarray, high: int) -> np.ndarray:
    """A character has only two colours. The rest of its blocks take the nearer one."""
    colours = np.array([rgb(colour) for colour in COLOURS])
    apart = ((colours[:, None] - colours[None]) ** 2).sum(2)
    down, across = blocks.shape
    cells = blocks.reshape(down // high, high, across // 2, 2).transpose(0, 2, 1, 3).reshape(-1, high * 2)
    counts = np.zeros((len(cells), len(COLOURS)), int)
    np.add.at(counts, (np.arange(len(cells))[:, None], cells), 1)
    # Lines first when it is a close thing
    counts[:, 1] += counts[:, 1] > 0
    kept = np.argsort(-counts, 1, kind="stable")[:, :2]
    kept[:, 1] = np.where(np.take_along_axis(counts, kept[:, 1:], 1)[:, 0] > 0, kept[:, 1], kept[:, 0])
    cells = np.take_along_axis(kept, apart[cells[:, :, None], kept[:, None, :]].argmin(2), 1)
    return cells.reshape(down // high, across // 2, high, 2).transpose(0, 2, 1, 3).reshape(down, across)


def reduce(path: Path, numbers: range) -> list[list[bytes]]:
    big = film.Film(path)
    old = np.frombuffer(big.colours, np.uint8).reshape(-1, 3).astype(int)
    new = np.array([rgb(colour) for colour in COLOURS])
    dark = old @ [0.299, 0.587, 0.114] < DARK
    nearest = ((old[:, None] - new[None]) ** 2).sum(2).argmin(1)
    nearest[dark] = 1
    found = []
    for number in numbers:
        picture = nearest[np.array(Image.open(io.BytesIO(big.png(number))))]
        sizes = []
        for wide in WIDTHS:
            for high in INK_SHARE:
                sizes.append(two_colours(shrink(picture, wide, high), high).astype(np.uint8).tobytes())
        found.append(sizes)
    big.close()
    return found


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("film", type=Path)
    parser.add_argument("folder", type=Path)
    given = parser.parse_args()
    big = film.Film(given.film)
    big.close()
    given.folder.mkdir(exist_ok=True)
    with ProcessPoolExecutor() as pool:
        parts = [range(start, min(start + 48, big.count), STEP) for start in range(0, big.count, 48)]
        frames = [sizes for part in pool.map(partial(reduce, given.film), parts) for sizes in part]
        for index, (wide, high) in enumerate((wide, high) for wide in WIDTHS for high in INK_SHARE):
            shown = [sizes[index] for sizes in frames]
            path = given.folder / f"{wide}x{high}.film"
            film.save(path, wide * 2, len(shown[0]) // (wide * 2), big.fps // STEP, bytes(sum(map(rgb, COLOURS), [])), shown, pool.map)
            print(path, len(shown), path.stat().st_size)


if __name__ == "__main__":
    main()
