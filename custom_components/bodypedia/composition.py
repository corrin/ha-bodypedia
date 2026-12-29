"""Offline analysis of parsed response integers from the bundled ARM64 SDK.

This is the response-to-report stage. No estimate is made from raw electrodes.
The Flutter app may use a different report format.
"""

from collections.abc import Sequence
from math import isfinite, trunc

SEGMENTS = ("left_arm", "right_arm", "trunk", "left_leg", "right_leg")
FREQUENCIES = (5, 50, 250)


def resource(weight: float, bands: dict):
    """Return only the measurement fields in the app's upload order."""
    if not isfinite(weight) or weight <= 0:
        raise ValueError("Positive weight required")
    if set(bands) != set(FREQUENCIES):
        raise ValueError("Expected 5, 50 and 250 kHz readings")
    result = {"p3": int(weight * 10 + 0.5)}
    for hz in FREQUENCIES:
        row = bands[hz]
        if set(row) != set(SEGMENTS) or any(
            type(v) is not int or not 0 <= v <= 65535 for v in row.values()
        ):
            raise ValueError("Invalid segment group")
        for segment, code in zip(
            ("right_arm", "left_arm", "trunk", "right_leg", "left_leg"),
            ("ra", "la", "tr", "rl", "ll"),
            strict=True,
        ):
            result[f"{code}_{hz}k_r"] = row[segment]
    return result


def bridge_fields(weight: float, bands: dict):
    """Measurement-only portion of WeightSdk2Plugin's onUploadRaw event."""
    named = resource(weight, bands)
    detail = {"p3": named.pop("p3")}
    detail.update({f"p{i}": value for i, value in enumerate(named.values(), 4)})
    return {"detail": detail, "resource": named}


def report(*, values: Sequence[int], weight_kg: float, height_cm: int, sex_code: int):
    """Reconstruct numeric fields from the SDK's parsedValues array.

    Indices are zero-based. The native method tests the sex argument against
    one. These branches carry no inferred gender labels.
    """
    if len(values) < 65 or any(
        type(v) is not int or not -(2**31) <= v < 2**31 for v in values
    ):
        raise ValueError("Expected at least 65 signed 32-bit response integers")
    if (
        type(height_cm) is not int
        or height_cm <= 0
        or type(sex_code) is not int
        or not isfinite(weight_kg)
        or weight_kg <= 0
    ):
        raise ValueError("Invalid profile or weight")
    v = [x / 10000 for x in values]
    one = sex_code == 1
    lower, upper = (0.10, 0.20) if one else (0.18, 0.28)
    fraction = (values[20] - 200 if v[20] > lower else values[20]) / 10000
    if not 0 <= fraction <= 1:
        raise ValueError("Invalid response fat fraction")
    fat = weight_kg * fraction
    lean = weight_kg - fat
    water = lean - v[18] - v[1]
    skeletal = v[1] * (2.85 if one else 2.7)
    percent = fraction * 100
    if one:
        factor = 0.96 if skeletal < v[48] or percent <= 20 else 1
    elif percent <= 28:
        factor = 0.94
    elif height_cm < 159:
        factor = 0.96 if percent <= 31 else 0.97
    else:
        factor = 0.95 if percent <= 31 else 0.96
    waist = v[11] * factor
    return {
        "source": "unverified_native_response_layout",
        "weight_kg": weight_kg,
        "bmi": weight_kg / (height_cm * height_cm / 10000),
        "body_fat_percent": percent,
        "fat_mass_kg": fat,
        "lean_mass_kg": lean,
        "muscle_mass_kg": lean - v[2],
        "protein_kg": v[1],
        "skeletal_muscle_kg": skeletal,
        "water_kg": water,
        "water_percent": 100 * water / weight_kg,
        "mineral_mass_kg": v[18],
        "bone_mineral_mass_kg": v[2],
        "visceral_fat_index": trunc(v[60]),
        "metabolism": v[63],
        "score": v[62],
        "segment_muscle_kg": {
            name: trunc(values[i] / 100) / 100 for i, name in enumerate(SEGMENTS, 5)
        },
        "circumference": {
            "bust": v[10],
            "neck": v[16],
            "waist": waist,
            "hip": v[17],
            "left_arm": v[13],
            "right_arm": v[12],
            "left_leg": v[15],
            "right_leg": v[14],
        },
        "waist_hip_ratio": waist / v[17] if v[17] else None,
        "ranges": {
            "weight": v[45:47],
            "bmi": v[52:54],
            "fat_mass": v[49:51],
            "fat_fraction": [lower, upper],
            "protein": v[23:25],
            "skeletal_muscle": v[47:49],
            "water": v[21:23],
            "minerals": v[25:27],
            "metabolism": v[43:45],
            "waist_hip_ratio": v[41:43],
        },
    }
