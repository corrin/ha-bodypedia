"""Exploratory adult fat mass estimates. No vendor response or legacy correction."""

from math import isfinite

from .composition import FREQUENCIES

# Malavolti et al., Ann Hum Biol 2003, tables 1, 2 and 4.
# https://www.inbody.sk/dokumenty/ffm-bedogni-2003.pdf
# The ratio of pooled means is our approximation, not a fitted individual model.
R500_OVER_R250 = (42 * 906 + 68 * 1084) / (42 * 937 + 68 * 1119)
PARTS = ("ra", "la", "tr", "rl", "ll")


def estimate(*, weight_kg, height_cm, age, resource, ohms_per_count):
    """Estimate from a single completed scan in the Android resource layout."""
    if type(age) is not int or not 21 <= age <= 82:
        raise ValueError("Outside the study age range of 21 to 82 years")
    for value in (height_cm, weight_kg, ohms_per_count):
        if type(value) not in (int, float) or not isfinite(value) or value <= 0:
            raise ValueError(
                "Height, weight and resistance scale must be positive and finite"
            )
    if not isinstance(resource, dict):
        raise ValueError("Missing segment readings")
    total = 0
    for part in PARTS:
        readings = [resource.get(f"{part}_{freq}k_r") for freq in FREQUENCIES]
        if any(type(r) is not int or not 0 < r <= 65535 for r in readings):
            raise ValueError("Expected 15 positive raw resistance readings")
        low, mid, high = readings
        if not low > mid > high:
            raise ValueError("Segment readings fail the SDK frequency check")
        total += high

    measured = total * ohms_per_count
    proxy = measured * R500_OVER_R250
    if not isfinite(measured) or proxy <= 0:
        raise ValueError("Invalid resistance conversion")
    # Height is in centimetres. The index uses the sum of all five segments.
    ffm = 2.4 + 1.6 * height_cm * height_cm / proxy
    if not 0 < ffm < weight_kg:
        raise ValueError(
            "Implausible fat-free mass. Check the weight unit and resistance scale"
        )
    fat = weight_kg - ffm
    unadjusted = 2.4 + 1.6 * height_cm * height_cm / measured
    return {
        "source": "experimental_malavolti_250khz_v1",
        "validated_on_bodypedia": False,
        "assumed_ohms_per_count": ohms_per_count,
        "resistance_sum_250_ohm": measured,
        "estimated_resistance_sum_500_ohm": round(proxy, 2),
        "weight_kg": weight_kg,
        "fat_free_mass_kg": round(ffm, 1),
        "fat_mass_kg": round(fat, 1),
        "body_fat_percent": round(100 * fat / weight_kg, 1),
        "frequency_adjustment_percentage_points": round(
            100 * (unadjusted - ffm) / weight_kg, 2
        ),
    }
