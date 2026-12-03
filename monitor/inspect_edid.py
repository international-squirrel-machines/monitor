"""Inspect a complete EDID capture from the ISM monitor DDC path."""

import argparse
import json
from pathlib import Path

BLOCK_SIZE = 128
HEADER = bytes.fromhex("00 ff ff ff ff ff ff 00")


def inspect_edid(data: bytes) -> dict:
    if len(data) < BLOCK_SIZE or len(data) % BLOCK_SIZE:
        raise ValueError("expected complete 128-byte EDID blocks")
    if data[:len(HEADER)] != HEADER:
        raise ValueError("invalid base-block header")
    extensions = data[126]
    if len(data) != (1 + extensions) * BLOCK_SIZE:
        raise ValueError("capture length does not match the advertised extension count")
    for index in range(1 + extensions):
        start = index * BLOCK_SIZE
        if sum(data[start:start + BLOCK_SIZE]) % 256:
            raise ValueError(f"checksum failed in block {index}")

    manufacturer_code = int.from_bytes(data[8:10], "big")
    letters = [(manufacturer_code >> shift) & 0x1f for shift in (10, 5, 0)]
    if manufacturer_code & 0x8000 or any(not 1 <= letter <= 26 for letter in letters):
        raise ValueError("invalid manufacturer identifier")
    return {
        "manufacturer": "".join(chr(ord("A") + letter - 1) for letter in letters),
        "product_code": int.from_bytes(data[10:12], "little"),
        "edid_version": f"{data[18]}.{data[19]}",
        "extension_tags": [data[block * BLOCK_SIZE] for block in range(1, 1 + extensions)],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    args = parser.parse_args()
    try:
        with args.capture.open("rb") as capture:
            data = capture.read(256 * BLOCK_SIZE + 1)
        report = inspect_edid(data)
    except (OSError, ValueError) as error:
        parser.exit(2, f"EDID capture: {error}\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
