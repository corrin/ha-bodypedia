"""Check Flutter ARM64 call sites against a local APK and Blutter object pool."""

import argparse
import re
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from struct import unpack_from
from zipfile import ZipFile

from elftools.elf.elffile import ELFFile

from custom_components.bodypedia.flutter import BODY_ARGUMENTS, BODY_DELAY_MS, METRICS

from .verify_native import APK_DIGEST


def verify(apk, pool):
    blob = apk.read_bytes()
    if sha256(blob).hexdigest() != APK_DIGEST:
        raise ValueError("Unexpected APK build")
    with ZipFile(BytesIO(blob)) as archive:
        elf = ELFFile(BytesIO(archive.read("lib/arm64-v8a/libapp.so")))
    text = elf.get_section_by_name(".text")
    code = text.data()

    def word(pc):
        return unpack_from("<I", code, pc - text["sh_addr"])[0]

    objects = {}
    for line in pool.read_text(encoding="utf8", errors="replace").splitlines():
        match = re.match(r"\[pp\+0x([0-9a-f]+)\] (.*)", line)
        if match:
            slot = int(match[1], 16)
            if match[2].startswith("UnlinkedCall: "):
                slot += 8
            objects[slot] = match[2]

    def check(ok, pc):
        if not ok:
            raise ValueError(f"Unexpected Flutter instruction or object at {pc:#x}")

    def obj(pc):
        # ADD Xn, X27, #page, LSL #12 followed by LDR Xt, [Xn, #offset].
        add, ldr = word(pc), word(pc + 4)
        if (
            add & 0xFFC003E0 != 0x91400360
            or ldr & 0xFFC00000 != 0xF9400000
            or (ldr >> 5) & 31 != add & 31
        ):
            return ""
        return objects.get(((add >> 10) & 4095) * 4096 + ((ldr >> 10) & 4095) * 8, "")

    for pc, label in {
        0x809E3C: "(0x80b468)",
        0x80B540: "setBodyMode",
        0xB0717C: "setBodyMode",
        0xAE2628: "weightNotify",
        0xAE2970: "onIQFatNotify",
        0xAE3430: "onIQFatErrorNotify",
        0xAD7CB0: "uploadCurrentStatistic",
        0xAE3C90: "onUploadRaw",
        0xAD6084: "Index/saveData",
        0xAE48F4: "Index/saveDataSdkFlutter",
    }.items():
        check(label in obj(pc), pc)
    for pc, target in {
        0x80B654: 0x807A58,
        0x807AA0: 0xB070E0,
        0xAE3414: 0x5937A8,
        0x593824: 0xAD7A64,
        0xAE3D08: 0xAD5B44,
        0xAD608C: 0xABABB8,
    }.items():
        check(word(pc) == 0x94000000 | (((target - pc) // 4) & 0x3FFFFFF), pc)
    for pc, name in zip(
        (0xB07114, 0xB07128, 0xB0713C, 0xB0714C), BODY_ARGUMENTS, strict=True
    ):
        check(f'"{name}"' in obj(pc), pc)
        value = BODY_ARGUMENTS[name]
        if value:
            # Dart small integers have the low bit clear.
            check(word(pc + 12) == 0xD2800010 | (value << 6), pc + 12)
        else:
            check(word(pc + 12) & 31 == 31, pc + 12)
    duration = ((word(0x809DB8) >> 5) & 65535) | (((word(0x809DBC) >> 5) & 65535) << 16)
    check(duration * 5 == BODY_DELAY_MS * 1000, 0x809DB8)
    check((word(0x80B4B4) >> 10) & 4095 == 3, 0x80B4B4)
    fields = {
        obj(pc).split('"')[1] for pc in range(0x606320, 0x60F590, 4) if '"' in obj(pc)
    }
    for name, (key, group, low, high) in METRICS.items():
        missing = {key, group, low, high} - {None} - fields
        if missing:
            raise ValueError(f"Missing report references for {name}: {missing}")
    print(
        f"Verified callback references, calls, animation constants, body arguments and {len(METRICS)} report field sets"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("apk", type=Path)
    parser.add_argument("pool", type=Path)
    args = parser.parse_args()
    verify(args.apk, args.pool)
