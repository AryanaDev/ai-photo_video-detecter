from __future__ import annotations

from collections import OrderedDict
from copy import deepcopy
from dataclasses import replace

from app.models.domain import LayerExecutionResult

_MAX_LAYER_CACHE_ITEMS = 48
_LAYER_CACHE: OrderedDict[tuple[str, str, str], LayerExecutionResult] = OrderedDict()


def make_layer_cache_key(*, layer_name: str, sha256: str, model_version: str) -> tuple[str, str, str]:
    return (layer_name, sha256, model_version)


def get_cached_layer_result(cache_key: tuple[str, str, str]) -> LayerExecutionResult | None:
    cached = _LAYER_CACHE.get(cache_key)
    if cached is None:
        return None
    _LAYER_CACHE.move_to_end(cache_key)
    result = deepcopy(cached)
    result.details = {
        **result.details,
        "cache_hit": True,
        "cache_key": ":".join(cache_key),
    }
    return result


def store_cached_layer_result(
    cache_key: tuple[str, str, str],
    result: LayerExecutionResult,
) -> None:
    cloned = replace(
        result,
        warnings=deepcopy(result.warnings),
        details=deepcopy(result.details),
        evidence_items=deepcopy(result.evidence_items),
        candidate_contradictions=deepcopy(result.candidate_contradictions),
    )
    cloned.details.pop("cache_hit", None)
    cloned.details["cache_key"] = ":".join(cache_key)
    _LAYER_CACHE[cache_key] = cloned
    _LAYER_CACHE.move_to_end(cache_key)
    while len(_LAYER_CACHE) > _MAX_LAYER_CACHE_ITEMS:
        _LAYER_CACHE.popitem(last=False)
