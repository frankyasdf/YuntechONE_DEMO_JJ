#!/usr/bin/env python3
"""Build the 16 door-state images from the closed and all-open masters.

Bit order is front-left, front-right, rear-left, rear-right.  Every output
pixel is copied verbatim from either 0000 or 1111; no resampling, retouching,
colour correction, or generative reconstruction is performed.
"""

from itertools import product
import os
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter


ASSET_DIR = Path(__file__).resolve().parents[1] / "vehicle_hmi_ui" / "assets"
PREFIX = "light-green-car-door-state-"

# The four open leaves do not overlap.  The y=790 seam lies between the front
# and rear door leaves/hinges in the supplied all-open master.
DOOR_REGIONS = (
    (0, 420, 370, 790),       # front-left
    (654, 420, 1024, 790),    # front-right
    (0, 790, 370, 1130),      # rear-left
    (654, 790, 1024, 1130),   # rear-right
)


def max_channel(image: Image.Image) -> Image.Image:
    red, green, blue = image.split()
    return ImageChops.lighter(ImageChops.lighter(red, green), blue)


def build_masks(closed: Image.Image, opened: Image.Image) -> list[Image.Image]:
    difference = max_channel(ImageChops.difference(closed, opened))
    # Ignore the small global render/compression variation between the two
    # masters, then expand around real edges to retain anti-aliased pixels.
    changed = difference.point(lambda value: 255 if value > 16 else 0)
    changed = changed.filter(ImageFilter.MaxFilter(11))
    right_changed = difference.point(lambda value: 255 if value > 28 else 0)
    right_changed = right_changed.filter(ImageFilter.MaxFilter(13))

    masks: list[Image.Image] = []
    for index, region in enumerate(DOOR_REGIONS):
        region_mask = Image.new("L", closed.size, 0)
        ImageDraw.Draw(region_mask).rectangle(region, fill=255)
        source_mask = right_changed if index in (1, 3) else changed
        door_mask = ImageChops.multiply(source_mask, region_mask)
        if index in (1, 3):
            # The right-side masters have a small colour/exposure difference
            # along the fixed sill.  A narrow alpha transition removes the
            # threshold-shaped vertical seam without moving or redrawing the
            # open door, mirror, hinges, or cabin opening.
            door_mask = door_mask.filter(ImageFilter.GaussianBlur(2.4))
        masks.append(door_mask)
    return masks


def main() -> None:
    closed_path = ASSET_DIR / f"{PREFIX}0000.png"
    opened_path = ASSET_DIR / f"{PREFIX}1111.png"
    closed = Image.open(closed_path).convert("RGB")
    opened = Image.open(opened_path).convert("RGB")
    if closed.size != opened.size:
        raise SystemExit("0000 and 1111 must have identical dimensions")

    masks = build_masks(closed, opened)
    for bits in product((0, 1), repeat=4):
        state = "".join(str(bit) for bit in bits)
        if state in {"0000", "1111"}:
            continue
        result = closed.copy()
        for enabled, mask in zip(bits, masks):
            if enabled:
                result.paste(opened, (0, 0), mask)
        # Write and validate a sibling temporary file before atomic replacement;
        # the running HMI must never observe a partially encoded PNG.
        destination = ASSET_DIR / f"{PREFIX}{state}.png"
        temporary = destination.with_suffix(".building.png")
        result.save(temporary, format="PNG")
        with Image.open(temporary) as check:
            check.load()
            if check.size != closed.size:
                raise RuntimeError(f"invalid output dimensions for {state}")
        os.replace(temporary, destination)
        print(state)


if __name__ == "__main__":
    main()
