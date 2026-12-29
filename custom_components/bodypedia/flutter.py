"""Offline interpretation of BodyPedia's Flutter report screen.

Only fields referenced in the report UI are selected. The wire units and
presentation format require a paired app report before conversion.
"""

from math import isfinite

BODY_ARGUMENTS = {"currType": 5, "currMode": 1, "zkj": 0, "frequencyNum": 3}
# The measured animation duration is a controller parameter. Actual delivery
# depends on Flutter scheduling, cancellation and the active screen.
BODY_DELAY_MS = (3 + 2) * 500

# (data field, analysis group, optional lower and upper fields)
METRICS = {
    "weight": ("p3", "j_0", "a45", "a46"),
    "body_fat_percent": ("a20", "j_12", "a55", "a56"),
    "skeletal_muscle": ("a68", "j_11", "a47", "a48"),
    "water": ("a0", "j_13", "a21", "a22"),
    "protein": ("a1", "j_14", "a23", "a24"),
    "minerals": ("a18", "j_15", "a25", "a26"),
    "bmi": ("a51", "j_3", "a52", "a53"),
    "waist_hip_ratio": ("a61", "j_5", "a41", "a42"),
    "visceral_fat_level": ("a60", "j_9", None, None),
    "basal_metabolic_rate": ("a63", "j_16", "a43", "a44"),
    "edema_evaluation": ("a64", "j_7", None, None),
    "score": ("a62", "j_8", None, None),
}


def profile_arguments(*, sex, age, height):
    """Reconstruct the three numeric Android method arguments for local tests."""
    if type(sex) not in (int, str) or type(age) is not int or age <= 0:
        raise ValueError("Expected an SDK sex code and positive integer age")
    if type(height) not in (str, int, float):
        raise ValueError("Expected numeric height")
    height = float(height)
    if not isfinite(height) or height < 1:
        raise ValueError("Expected positive height")
    return {"sex": 1 if sex in (1, "1") else 2, "age": age, "height": int(height)}


def _number(value):
    if type(value) not in (int, float, str):
        raise ValueError("Expected a numeric report field")
    n = float(value)
    if not isfinite(n):
        raise ValueError("Non-finite report field")
    return n


def flutter_report(document):
    """Accept a save result, a detail page model or its inner data map."""
    if not isinstance(document, dict):
        raise ValueError("Expected a report object")
    if "code" in document:
        if document["code"] != 200:
            raise ValueError("Unsuccessful save result")
        document = document.get("data")
    if not isinstance(document, dict):
        raise ValueError("Missing report model")
    data = document.get("data", document)
    if not isinstance(data, dict):
        raise ValueError("Expected report data")
    if "resource" in document and "detail" in document and data is document:
        raise ValueError("Measurement inputs cannot supply report fields")
    metrics = {}
    for name, (key, group, low, high) in METRICS.items():
        if data.get(key) in (None, ""):
            continue
        item = {"field": key, "value": _number(data[key]), "analysis_group": group}
        if low and high and all(data.get(k) not in (None, "") for k in (low, high)):
            item["range"] = [_number(data[low]), _number(data[high])]
        metrics[name] = item
    if not metrics.keys() - {"weight"}:
        raise ValueError("Missing composition report fields")
    result = {"source": "unverified_flutter_display_fields", "metrics": metrics}
    for key in ("unit", "wunit"):
        unit = document.get(key, data.get(key))
        if type(unit) in (int, str) and len(str(unit)) <= 12:
            result[key] = unit
    return result
