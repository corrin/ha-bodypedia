"""Compare reconstructed numeric outputs with a bounded offline ARM64 block."""

import argparse
import math
import random
import struct
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import unicorn as u
from elftools.elf.elffile import ELFFile
from unicorn.arm64_const import UC_ARM64_REG_SP, UC_ARM64_REG_X29

from custom_components.bodypedia.composition import (
    FREQUENCIES,
    SEGMENTS,
    bridge_fields,
    report,
)

APK_DIGEST = "f68e782606d03a9cc367233163d4f83af0fea1b100d9b0919b1f2adc1e297bf3"


def verify_bridge(archive):
    """Check for shared field names only. String presence cannot prove execution."""
    groups = {freq: dict.fromkeys(SEGMENTS, 0) for freq in FREQUENCIES}
    fields = bridge_fields(1, groups)
    names = {
        "onUploadRaw",
        "uploadCurrentStatistic",
        "uploadHistoryStatistic",
        *fields,
        *fields["resource"],
    }
    for entry in ("classes.dex", "lib/arm64-v8a/libapp.so"):
        data = archive.read(entry)
        expected = names | set(fields["detail"]) if entry.endswith(".dex") else names
        missing = sorted(key for key in expected if key.encode("ascii") not in data)
        if missing:
            raise AssertionError((entry, missing))
        print(f"{entry} contains {len(expected)} expected bridge strings")


def verify(path):
    data = path.read_bytes()
    if sha256(data).hexdigest() != APK_DIGEST:
        raise ValueError(
            "Unsupported APK build. Arithmetic offsets require the documented digest."
        )
    with ZipFile(BytesIO(data)) as archive:
        verify_bridge(archive)
        elf = ELFFile(BytesIO(archive.read("lib/arm64-v8a/libnewweightsdk.so")))
    # Read-only code and constants, separate writable stack and parameter memory.

    cpu = u.Uc(u.UC_ARCH_ARM64, u.UC_MODE_ARM)
    cpu.mem_map(0x10000, 0x10000, u.UC_PROT_READ | u.UC_PROT_EXEC)
    for name in (".rodata", ".text"):
        sec = elf.get_section_by_name(name)
        start = sec["sh_addr"]
        cpu.mem_write(start, sec.data()[: 0x20000 - start])
    sp = 0x40000
    bp = sp + 0x8D0
    arr = 0x41000
    cpu.mem_map(sp, 0x2000, u.UC_PROT_READ | u.UC_PROT_WRITE)

    def put(a, f, v):
        cpu.mem_write(a, struct.pack("<" + f, v))

    def get(o):
        return struct.unpack("<d", cpu.mem_read(sp + o, 8))[0]

    # Synthetic arrays test numerical equivalence only. They are not personal measurements.
    rng = random.Random(7)
    errors = set()
    for k in range(120):
        t = k % 2
        h = rng.randrange(145, 200)
        w = rng.uniform(50, 110)
        v = [rng.randrange(10000, 650000) for _ in range(65)]
        v[20] = rng.choice(
            [1000, 1001, 1800, 1801, 2200, 3000, 3300, rng.randrange(500, 5000)]
        )
        cpu.mem_write(sp, bytes(4096))
        cpu.mem_write(arr, struct.pack("<65i", *v))
        cpu.reg_write(UC_ARM64_REG_SP, sp)
        cpu.reg_write(UC_ARM64_REG_X29, bp)
        for off, fmt, val in [
            (-12, "i", t),
            (-16, "i", 40),
            (-20, "i", h),
            (-32, "d", w),
            (-40, "Q", arr),
        ]:
            put(bp + off, fmt, val)
        for off, val in [(0x5A0, 0.2), (0x5A8, 0.96), (0x5B0, 0.94)]:
            put(sp + off, "d", val)
        cpu.emu_start(0x1C6D8, 0x1E3C0, timeout=100000, count=4000)
        if cpu.reg_read(u.arm64_const.UC_ARM64_REG_PC) != 0x1E3C0:
            raise RuntimeError("Arithmetic block stopped early")
        r = report(values=v, height_cm=h, weight_kg=w, sex_code=t)
        for name, off in {
            "body_fat_percent": 0x860,
            "fat_mass_kg": 0x858,
            "lean_mass_kg": 0x838,
            "bmi": 0x830,
            "muscle_mass_kg": 0x728,
            "protein_kg": 0x720,
            "skeletal_muscle_kg": 0x6F8,
            "waist": 0x698,
            "hip": 0x690,
            "waist_hip_ratio": 0x688,
            "water_kg": 0x620,
            "mineral_mass_kg": 0x640,
            "score": 0x5C8,
            "metabolism": 0x5E8,
            "left_arm": 0x7A8,
            "right_arm": 0x798,
            "left_leg": 0x788,
            "right_leg": 0x778,
            "trunk": 0x768,
        }.items():
            a = (r | r["circumference"] | r["segment_muscle_kg"])[name]
            b = get(off) * (100 if name == "body_fat_percent" else 1)
            if not math.isclose(a, b, abs_tol=1e-7) and name not in errors:
                print(k, t, h, v[20], name, a, b)
                errors.add(name)
    if errors:
        raise AssertionError(sorted(errors))
    print("120 test vectors passed across 19 fields")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("apk", type=Path)
    verify(parser.parse_args().apk)
