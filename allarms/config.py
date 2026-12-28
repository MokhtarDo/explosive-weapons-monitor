"""إعدادات التشغيل اليومي: المصادر والقواميس (نفس مصادر المشروع الأصلي)."""
from __future__ import annotations

import os
from functools import lru_cache

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load(rel_path: str) -> dict:
    with open(os.path.join(ROOT, rel_path), encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


@lru_cache(maxsize=None)
def base_cfg() -> dict:
    return _load("config/config.yml")


@lru_cache(maxsize=None)
def deals_cfg() -> dict:
    cfg = dict(base_cfg())
    cfg.update(_load("allarms/deals_sources.yml"))
    return cfg


@lru_cache(maxsize=None)
def incidents_cfg() -> dict:
    cfg = dict(base_cfg())
    cfg.update(_load("allarms/incidents_sources.yml"))
    return cfg


@lru_cache(maxsize=None)
def categories() -> dict:
    return _load("allarms/categories.yml")


@lru_cache(maxsize=None)
def keywords() -> dict:
    return _load("config/keywords.yml")


@lru_cache(maxsize=None)
def gazetteer() -> dict:
    return _load("config/gazetteer.yml")


def state_dir() -> str:
    return os.environ.get("TELEGRAM_STATE_DIR") or os.path.join(ROOT, "state")


def state_path(name: str) -> str:
    return os.path.join(state_dir(), name)
