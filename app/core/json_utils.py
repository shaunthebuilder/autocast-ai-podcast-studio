from __future__ import annotations

import json
import re


def extract_json_object(text: str) -> str:
    return extract_json_value(text)


def extract_json_value(text: str) -> str:
    candidate = _strip_code_fence(text).strip()
    if not candidate:
        raise ValueError("No JSON object found in model output.")

    decoder = json.JSONDecoder()
    for index, char in enumerate(candidate):
        if char not in "{[":
            continue
        try:
            parsed, end = decoder.raw_decode(candidate[index:])
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict | list):
            return candidate[index : index + end]

    raise ValueError("No JSON object found in model output.")


def _strip_code_fence(text: str) -> str:
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, flags=re.DOTALL | re.IGNORECASE)
    if fenced is not None:
        return fenced.group(1)
    return text
