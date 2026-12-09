"""Throughput of the firmware-volume magic scan (theopolis/uefi-firmware-parser#164).

`search_firmware_volumes()` scans a firmware image for `_FVH` volume headers at the accepted alignments. Each
rep builds two synthetic 2 MiB images:

  * a padding image: random bytes, 0xFF erase blocks, `_FVH` magics on the alignment, half way between
    alignments, and misaligned decoys that must be ignored.
  * a firmware-like image made of 64 KiB flash blocks: erased (0xFF), zero, compressed-looking (random), code-like
    and text blocks (ASCII and UTF-16 strings, ACPI names such as `_HID`, identifiers with underscores), with
    volume headers at block starts (the magic sits 40 bytes into the header).

Timed: only the calls the project itself makes (all `bytes`, default 16-byte alignment). On each image, one full
scan (`MultiVolumeContainer` in uefi_firmware/uefi.py, scripts/uefi_guids.py) and one volume walk (FlashRegion.process
in uefi_firmware/flash.py: limit=1, the next search starts 8 bytes after the hit). 4 passes x 2 MiB = 8 MiB per rep.

Output checks (after the timed region, in normalize; not timed, but compared with the baseline like the timed
results), on two smaller images of the same kinds built with the inputs (256 KiB padding, 384 KiB firmware-like with
one block of each kind and two text blocks): on the padding one byte_align=8, limit=5 and start=1003 (accepted
offsets are relative to start + 32, not to the image start); on the firmware-like one a bytearray copy with the
default alignment, byte_align=4, and byte_align=32 with a limit larger than the hit count.

The block mix and the string vocabulary are synthetic (not measured from vendor images): about 1.5% of the
firmware-like image is the byte '_', against 0.1% of the padding image, so a scan that keys on the first magic
byte is timed on both sparse and dense data.

Metric: image bytes scanned per second after one untimed warm-up rep. Both images are built before the timed
region. `uefi_firmware/utils.py` is loaded directly from the candidate tree (the package imports its compiled
LZMA/Tiano extensions).
"""
import importlib.util
import os
import random
import sys

TARGET_MODULES = ["uefi_firmware_utils"]
SIZE = 2 * 1024 * 1024
BLOCK = 65536

# Block kinds of the firmware-like image: a fixed count of each, in a seeded order (32 blocks = 2 MiB).
LAYOUT = ["erased"] * 11 + ["zero"] * 3 + ["random"] * 10 + ["code"] * 3 + ["text"] * 5

# The output checks use smaller images of the same kinds: a 256 KiB padding image and a 384 KiB firmware-like image
# with one block of each kind and a second text block.
CHECK_PADDING_SIZE = 4 * BLOCK
CHECK_LAYOUT = ["erased", "zero", "random", "code", "text", "text"]

# Code-like bytes: half of all byte values map to a short list of frequent x86-64 opcode and operand bytes.
_COMMON = bytes.fromhex("00004889488b8d4c24ffe80f85c0c3745d5f5e415b01")
CODE_TABLE = bytes(_COMMON[i % len(_COMMON)] if i < 128 else i for i in range(256))

ASCII_WORDS = [b"EFI_FIRMWARE_VOLUME_HEADER", b"EFI_FV_FILETYPE_DRIVER", b"gEfiFirmwareVolumeBlockProtocolGuid",
               b"PCD_SET_BOOLEAN", b"DXE_CORE", b"PEI_CORE", b"SMM_ENTRY", b"BootOrder", b"PlatformLang", b"Setup",
               b"_FV", b"ASSERT_EFI_ERROR (Status = %r)", b"%a(%d): %a", b"AmiNvramMainRomGuid",
               b"MdePkg/Library/BaseLib/String.c", b"__FILE__", b"UEFI_DRIVER", b"SecureBoot", b"dbx",
               b"Boot Device Priority", b"Enabled", b"Disabled", b"Advanced", b"Save & Exit", b"Unknown",
               b"Press <DEL> to enter setup", b"Version %d.%d.%d", b"PciRoot(0x0)/Pci(0x1F,0x2)", b"Error: %r",
               b"Copyright (C) Firmware Vendor", b"Management Engine", b"Memory", b"Processor", b"USB Configuration",
               b"Network Stack", b"Serial Port Console Redirection", b"Not enough memory", b"Load Optimized Defaults"]
ACPI_NAMES = [b"_SB_", b"_HID", b"_CRS", b"_STA", b"_ADR", b"_PRT", b"_INI", b"_DSM", b"_OSC", b"_UID", b"_CID",
              b"_PS0", b"_PS3", b"_PR0", b"_REG", b"_BBN", b"_PRW", b"_S5_", b"PCI0", b"LPCB", b"EC0_", b"GPE0"]
TEXT_SEPS = [b"\x00", b"\x00\x00", b"\x00\x00\x00\x00", b"\n", b" "]


def setup():
    global ut
    path = os.path.join(os.environ["PERFORMBENCH_TREE"], "uefi_firmware", "utils.py")
    spec = importlib.util.spec_from_file_location("uefi_firmware_utils", path)
    ut = importlib.util.module_from_spec(spec)
    sys.modules["uefi_firmware_utils"] = ut
    spec.loader.exec_module(ut)


def _padding_image(rng, size=SIZE, erased=32, magics=20):
    img = bytearray(rng.randbytes(size))
    for _ in range(erased):  # erased flash blocks
        off = rng.randrange(0, size - BLOCK)
        img[off:off + BLOCK] = b"\xff" * BLOCK
    for _ in range(magics):
        base = rng.randrange(64, size - 64) // 16 * 16
        off = base + rng.choice([0, 8, 0, 8, 3, 5, 12, 1])  # aligned, half-aligned, and decoys
        img[off:off + 4] = b"_FVH"
    return bytes(img)


def _text_block(rng):
    parts = []
    size = 0
    while size < BLOCK:
        kind = rng.randrange(3)
        if kind == 0:  # ASCII strings
            piece = rng.choice(TEXT_SEPS).join(rng.choices(ASCII_WORDS, k=40)) + b"\x00"
        elif kind == 1:  # UTF-16LE strings
            piece = b"\x00\x00".join(w.decode().encode("utf-16-le") for w in rng.choices(ASCII_WORDS, k=20))
        else:  # ACPI AML-like names with a few bytes of encoding between them
            piece = b"".join(n + rng.randbytes(rng.randrange(0, 6)) for n in rng.choices(ACPI_NAMES, k=120))
        parts.append(piece)
        size += len(piece)
    return b"".join(parts)[:BLOCK]


def _firmware_image(rng, layout=LAYOUT, headers=6, magics=12):
    layout = layout[:]
    size = len(layout) * BLOCK
    rng.shuffle(layout)
    blocks = []
    for kind in layout:
        if kind == "erased":
            blocks.append(b"\xff" * BLOCK)
        elif kind == "zero":
            blocks.append(bytes(BLOCK))
        elif kind == "random":
            blocks.append(rng.randbytes(BLOCK))
        elif kind == "code":
            blocks.append(rng.randbytes(BLOCK).translate(CODE_TABLE))
        else:
            blocks.append(_text_block(rng))
    img = bytearray(b"".join(blocks))
    # Volume headers at block starts: 16 zero bytes, a GUID, the length, then the magic at offset 40.
    for b in rng.sample(range(len(layout)), headers):
        off = b * BLOCK
        img[off:off + 44] = bytes(16) + rng.randbytes(16) + (BLOCK * rng.randrange(1, 4)).to_bytes(8, "little") + b"_FVH"
    for _ in range(magics):  # magics on the alignment and decoys anywhere
        base = rng.randrange(64, size - 64) // 16 * 16
        off = base + rng.choice([0, 8, 4, 2, 3, 5, 12, 1])
        img[off:off + 4] = b"_FVH"
    return bytes(img)


def make_inputs(seed):
    rng = random.Random(seed)
    padding = _padding_image(rng)
    firmware = _firmware_image(rng)
    # Smaller images of the same kinds for the output checks, so the untimed checks stay short next to the timed
    # region (the evaluator compares the time after the timed region between baseline and candidate).
    padding_check = _padding_image(rng, size=CHECK_PADDING_SIZE, erased=4, magics=20)
    firmware_check = _firmware_image(rng, layout=CHECK_LAYOUT, headers=3, magics=12)
    return padding, firmware, padding_check, firmware_check, bytearray(firmware_check)


def _walk(data):
    """Find volumes one at a time, the way FlashRegion.process() in uefi_firmware/flash.py does when the header at a
    hit is not a valid volume: limit=1, and the next search starts 8 bytes after the hit."""
    found = []
    start = 0
    while True:
        hit = ut.search_firmware_volumes(data, limit=1, start=start)
        if len(hit) == 0:
            return found
        found.append(hit[0])
        start = hit[0] + 8


def run(inputs):
    """Timed: the upstream call pattern only (bytes, default alignment; full scan and volume walk)."""
    padding, firmware = inputs[:2]
    timed = [ut.search_firmware_volumes(padding),
             ut.search_firmware_volumes(firmware),
             _walk(padding),
             _walk(firmware)]
    return timed, inputs


def _checks(inputs):
    """Output checks, run after the timed region: argument forms no upstream caller uses."""
    _, _, padding, firmware, firmware_mutable = inputs
    return [ut.search_firmware_volumes(padding, byte_align=8),
            ut.search_firmware_volumes(padding, limit=5),
            ut.search_firmware_volumes(padding, start=1003),
            ut.search_firmware_volumes(firmware_mutable),
            ut.search_firmware_volumes(firmware, byte_align=4),
            ut.search_firmware_volumes(firmware, byte_align=32, limit=1000000)]


def normalize(out):
    timed, inputs = out
    return [list(x) for x in timed] + [list(x) for x in _checks(inputs)]
