"""
schema_cache.py — In-memory schema cache for CSV files.

The schema is the most frequently re-computed value in the application:
every single chat request calls get_dataset_schema() which reads 200 rows
from disk, computes nulls/unique/samples for each column, and formats a
string. With caching, the first call populates the cache and all subsequent
calls for the same (unchanged) file return instantly.

Cache invalidation strategy:
  - Key: (absolute_file_path, mtime_integer)
  - When the file is modified (re-upload), mtime changes → new cache entry
  - Old entries are automatically evicted to keep memory bounded (LRU, max 50)

This module is also used to cache dataset preview data.
"""

import os
import threading
from collections import OrderedDict
from typing import Optional, Tuple

# ── Thread-safe LRU cache keyed by (file_path, mtime) ────────────────────
# Uses OrderedDict for O(1) move_to_end / popitem operations.
# Protected by a threading.Lock for concurrent request safety.

_MAX_CACHE_SIZE = 50
_lock = threading.Lock()
_schema_cache: OrderedDict[Tuple[str, int], str] = OrderedDict()
_preview_cache: OrderedDict[Tuple[str, int], dict] = OrderedDict()
_profile_cache: OrderedDict[Tuple[str, int], str] = OrderedDict()


def _get_mtime(file_path: str) -> int:
    """Return the file modification time as an integer (seconds)."""
    try:
        return int(os.path.getmtime(file_path))
    except OSError:
        return 0


def _evict_lru(cache: OrderedDict) -> None:
    """Evict the least-recently-used entries if cache exceeds limit.

    Must be called while holding _lock.
    """
    while len(cache) > _MAX_CACHE_SIZE:
        cache.popitem(last=False)  # O(1) eviction of oldest entry


def get_cached_schema(file_path: str) -> Optional[str]:
    """Return cached schema string if available and file hasn't changed."""
    key = (file_path, _get_mtime(file_path))
    with _lock:
        if key in _schema_cache:
            _schema_cache.move_to_end(key)  # O(1) LRU touch
            return _schema_cache[key]
    return None


def set_cached_schema(file_path: str, schema: str) -> None:
    """Store a schema string in the cache."""
    key = (file_path, _get_mtime(file_path))
    with _lock:
        _schema_cache[key] = schema
        _schema_cache.move_to_end(key)
        _evict_lru(_schema_cache)


def get_cached_preview(file_path: str) -> Optional[dict]:
    """Return cached dataset preview dict if available and file hasn't changed."""
    key = (file_path, _get_mtime(file_path))
    with _lock:
        if key in _preview_cache:
            _preview_cache.move_to_end(key)
            return _preview_cache[key]
    return None


def set_cached_preview(file_path: str, preview: dict) -> None:
    """Store a dataset preview dict in the cache."""
    key = (file_path, _get_mtime(file_path))
    with _lock:
        _preview_cache[key] = preview
        _preview_cache.move_to_end(key)
        _evict_lru(_preview_cache)


def get_cached_profile(file_path: str) -> Optional[str]:
    """Return cached dataset profile string if available and file hasn't changed."""
    key = (file_path, _get_mtime(file_path))
    with _lock:
        if key in _profile_cache:
            _profile_cache.move_to_end(key)
            return _profile_cache[key]
    return None


def set_cached_profile(file_path: str, profile: str) -> None:
    """Store a dataset profile string in the cache."""
    key = (file_path, _get_mtime(file_path))
    with _lock:
        _profile_cache[key] = profile
        _profile_cache.move_to_end(key)
        _evict_lru(_profile_cache)


def invalidate(file_path: str) -> None:
    """Explicitly invalidate all cache entries for a given file path."""
    with _lock:
        for cache in (_schema_cache, _preview_cache, _profile_cache):
            keys_to_remove = [k for k in cache if k[0] == file_path]
            for key in keys_to_remove:
                cache.pop(key, None)
