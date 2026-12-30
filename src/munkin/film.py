"""A film for terminals that show pictures: its file, and the orders that put a frame on the screen. No interface.

The frames share one set of colours. Those of one second are packed together, as they have most of their lines in common;
in the file every line of the picture is followed by the same line of the next frame.
"""
import base64
import json
import lzma
import struct
import zlib
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from functools import partial
from pathlib import Path

FILM = Path(__file__).with_name("away.film")
# The same film in blocks, by width and rows of blocks in a character
BLOCKS = Path(__file__).with_name("blocks")
QUADRANTS = " ▘▝▀▖▌▞▛▗▚▐▜▄▙▟█"
MAGIC = b"munkin film 1\n"
GROUP = 24
# Most a terminal takes in one piece
CHUNK = 4096
# One is shown while the other is loaded, so that nothing flickers. Unlikely numbers, as other programs may use small ones
NUMBERS = (77001, 77002)
STAGE_NUMBERS = (77003, 77004)


def clear(numbers: tuple[int, int] = NUMBERS) -> str:
    return "".join(f"\x1b_Ga=d,d=I,i={number},q=2\x1b\\" for number in numbers)


def pack(width: int, group: list[bytes]) -> bytes:
    lines = range(0, len(group[0]), width)
    return lzma.compress(b"".join(frame[at:at + width] for at in lines for frame in group), preset=9)


def save(path: Path, width: int, height: int, fps: int, colours: bytes, frames: list[bytes], do: Callable = map) -> None:
    """`frames` hold one byte for each pixel, its place in `colours`. The first pixel of the first frame is the paper.

    `do` may be the `map` of a pool, as packing takes long.
    """
    groups = list(do(partial(pack, width), [frames[start:start + GROUP] for start in range(0, len(frames), GROUP)]))
    head = {"width": width, "height": height, "fps": fps, "count": len(frames), "colours": colours.hex(),
            "paper": frames[0][0], "groups": [len(group) for group in groups]}
    path.write_bytes(MAGIC + json.dumps(head).encode() + b"\n" + b"".join(groups))


def chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


class Film:
    """Reads one group at a time, and the next one ahead of time. Raises OSError or ValueError for a file that is none."""

    def __init__(self, path: Path) -> None:
        self.path = path
        with path.open("rb") as file:
            if file.readline() != MAGIC:
                raise ValueError(f"{path} is not a film")
            head = json.loads(file.readline())
            at = file.tell()
        self.width, self.height, self.fps, self.count = (head[key] for key in ("width", "height", "fps", "count"))
        self.colours = bytes.fromhex(head["colours"])
        self.paper = "#" + self.colours[head["paper"] * 3:head["paper"] * 3 + 3].hex()
        self.places = []
        for length in head["groups"]:
            self.places.append((at, length))
            at += length
        self.reader = ThreadPoolExecutor(1)
        self.groups: dict[int, Future[bytes]] = {}

    def load(self, group: int) -> bytes:
        at, length = self.places[group]
        with self.path.open("rb") as file:
            file.seek(at)
            return lzma.decompress(file.read(length))

    def rows(self, number: int) -> list[bytes]:
        """The lines of the picture, a byte for each pixel."""
        group, at = divmod(number, GROUP)
        wanted = (group, (group + 1) % len(self.places))
        self.groups = {n: self.groups.get(n) or self.reader.submit(self.load, n) for n in wanted}
        lines, width = self.groups[group].result(), self.width
        many = len(lines) // (width * self.height)
        return [lines[start:start + width] for start in range(at * width, len(lines), many * width)]

    def png(self, number: int) -> bytes:
        """May take a moment, so not for the thread that draws."""
        # A PNG has a byte before each line that says how it is written: as it is
        rows = b"".join(b"\0" + row for row in self.rows(number))
        head = struct.pack(">IIBBBBB", self.width, self.height, 8, 3, 0, 0, 0)
        parts = (b"IHDR", head), (b"PLTE", self.colours), (b"IDAT", zlib.compress(rows, 1)), (b"IEND", b"")
        return b"\x89PNG\r\n\x1a\n" + b"".join(chunk(*part) for part in parts)

    def close(self) -> None:
        self.reader.shutdown(wait=False, cancel_futures=True)


def blocks(columns: int, lines: int, high: int) -> Path | None:
    """The largest block version that fits, with `high` rows of blocks in a character."""
    widths = [int(path.stem.split("x")[0]) for path in BLOCKS.glob(f"*x{high}.film")]
    wide = max((w for w in widths if w <= columns and round(w * 9 / 16 / 2) <= lines), default=0)
    return BLOCKS / f"{wide}x{high}.film" if wide else None


def sign(cell: bytes) -> tuple[str, int, int]:
    """The character for its blocks, row by row, with the colour in front and the one behind."""
    behind = cell[0]
    front = next((colour for colour in cell if colour != behind), behind)
    mask = sum(1 << at for at, colour in enumerate(cell) if colour != behind)
    if len(cell) == 4:
        return QUADRANTS[mask], front, behind
    # The first is never in front, so of the halves only the right one can come up, which has a sign of its own already
    return "▐" if mask == 42 else chr(0x1FB00 + mask - 1 - (mask > 21) - (mask > 42)) if mask else " ", front, behind


def place(columns: int, lines: int, cell: tuple[int, int], width: int, height: int) -> tuple[int, int, int, int]:
    """Column, line, columns and lines: as large as fits, in the middle."""
    scale = min(columns * cell[0] / width, lines * cell[1] / height)
    wide, high = max(1, int(width * scale / cell[0] + 1e-6)), max(1, int(height * scale / cell[1] + 1e-6))
    return (columns - wide) // 2, (lines - high) // 2, wide, high


def show(png: bytes, turn: int, at: tuple[int, int, int, int], is_moved: bool, numbers: tuple[int, int] = NUMBERS) -> str:
    """The orders that replace the last frame by this one, at once. The cursor stays where the app left it."""
    column, line, wide, high = at
    number, old = numbers[turn % 2], numbers[(turn + 1) % 2]
    data = base64.standard_b64encode(png).decode()
    found = ["\x1b[?2026h\x1b7", clear(numbers) if is_moved else "", f"\x1b[{line + 1};{column + 1}H"]
    keys = f"a=T,f=100,c={wide},r={high},i={number},p=1,C=1,q=2,"
    for start in range(0, len(data), CHUNK):
        found.append(f"\x1b_G{keys}m={int(start + CHUNK < len(data))};{data[start:start + CHUNK]}\x1b\\")
        keys = "q=2,"
    return "".join((*found, f"\x1b_Ga=d,d=I,i={old},q=2\x1b\\\x1b8\x1b[?2026l"))
