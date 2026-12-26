"""Read the source library (library.json): exact official text, one passage per citation."""
import json
from functools import lru_cache
from pathlib import Path

PATH = Path(__file__).with_name("library.json")


@lru_cache(maxsize=1)
def _cached() -> dict:
    data = json.loads(PATH.read_text(encoding="utf-8"))
    data["by_citation"] = {p["citation"]: p for p in data["passages"]}
    return data


def load() -> dict:
    return _cached()


def passage(citation: str, lib: dict | None = None, missing_ok: bool = False) -> dict | None:
    lib = lib or load()
    p = lib["by_citation"].get(citation) if "by_citation" in lib else \
        next((x for x in lib["passages"] if x["citation"] == citation), None)
    if p is None and not missing_ok:
        raise KeyError(f"{citation} is not in the source library")
    return p


def source_of(p: dict, lib: dict | None = None) -> dict:
    lib = lib or load()
    return next(s for s in lib["sources"] if s["id"] == p["source"])
