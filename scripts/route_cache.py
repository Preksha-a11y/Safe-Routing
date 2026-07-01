"""
route_cache.py -- LRU + TTL cache for TSA-NAMOA* route results
CRISP v1.0  |  Fix 1 / Latency Reduction

Cache key : (src, tgt, mode, tod, kde_version)
TTL       : 6 hours  (matches crime temporal decay half-life)
Max size  : 500 OD pairs  (LRU eviction)
"""

import hashlib
import time
from collections import OrderedDict
from typing import Any, Optional


class RouteCache:
    """LRU cache with TTL for route results."""

    TTL_SECONDS = 6 * 3600   # 6 hours
    MAX_SIZE    = 500

    def __init__(self):
        self._cache   = OrderedDict()
        self._hits    = 0
        self._misses  = 0
        self._expired = 0

    @staticmethod
    def make_key(src, tgt, mode, tod, kde_version=0):
        raw = f"{src}|{tgt}|{mode}|{tod}|{kde_version}"
        return hashlib.md5(raw.encode()).hexdigest()

    def get(self, src, tgt, mode, tod, kde_version=0):
        key = self.make_key(src, tgt, mode, tod, kde_version)
        if key not in self._cache:
            self._misses += 1
            return None
        result, ts = self._cache[key]
        if time.time() - ts > self.TTL_SECONDS:
            del self._cache[key]
            self._expired += 1
            self._misses  += 1
            return None
        self._cache.move_to_end(key)
        self._hits += 1
        return result

    def put(self, src, tgt, mode, tod, result, kde_version=0):
        key = self.make_key(src, tgt, mode, tod, kde_version)
        self._cache[key] = (result, time.time())
        self._cache.move_to_end(key)
        if len(self._cache) > self.MAX_SIZE:
            self._cache.popitem(last=False)

    @property
    def stats(self):
        total = self._hits + self._misses
        rate  = self._hits / max(total, 1) * 100
        return (f"RouteCache: {self._hits}/{total} hits ({rate:.1f}%) | "
                f"expired={self._expired} | size={len(self._cache)}")

    def reset(self):
        self._cache.clear()
        self._hits = self._misses = self._expired = 0


# Global singleton
ROUTE_CACHE = RouteCache()
