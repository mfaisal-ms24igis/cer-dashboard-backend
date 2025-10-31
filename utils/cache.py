from cachetools import TTLCache, LRUCache
from typing import Optional, Dict
import time

# Multi-level caching strategy for optimal performance
# High-frequency cache for recent tiles (short TTL, high priority)
hot_cache = TTLCache(maxsize=10000, ttl=1800)  # 30 minutes for frequently accessed tiles

# Medium-frequency cache for regular tiles
warm_cache = TTLCache(maxsize=30000, ttl=3600)  # 1 hour

# Cold cache for less frequently accessed tiles (longer TTL, larger size)
cold_cache = LRUCache(maxsize=50000)  # No TTL, LRU eviction

# Cache statistics
cache_stats = {
    "hot_hits": 0,
    "hot_misses": 0,
    "warm_hits": 0,
    "warm_misses": 0,
    "cold_hits": 0,
    "cold_misses": 0,
    "total_requests": 0,
    "wmts_hits": 0,
    "wms_hits": 0,
    "tile_sources": {}  # Track which source provided each tile
}

def get_cached_tile(key: str) -> Optional[bytes]:
    """Multi-level cache lookup with priority"""
    cache_stats["total_requests"] += 1

    # Check hot cache first
    tile = hot_cache.get(key)
    if tile is not None:
        cache_stats["hot_hits"] += 1
        return tile

    # Check warm cache
    tile = warm_cache.get(key)
    if tile is not None:
        cache_stats["warm_hits"] += 1
        # Promote to hot cache
        hot_cache[key] = tile
        return tile

    # Check cold cache
    tile = cold_cache.get(key)
    if tile is not None:
        cache_stats["cold_hits"] += 1
        # Promote to warm cache
        warm_cache[key] = tile
        return tile

    cache_stats["cold_misses"] += 1
    return None

def set_cached_tile(key: str, data: bytes, priority: str = "normal", source: str = "unknown"):
    """Multi-level cache storage with priority and source tracking"""
    if priority == "high":
        # High priority tiles go to hot cache
        hot_cache[key] = data
    elif priority == "medium":
        # Medium priority to warm cache
        warm_cache[key] = data
    else:
        # Normal priority to cold cache
        cold_cache[key] = data

    # Track tile source
    cache_stats["tile_sources"][key] = source
    if source == "WMTS":
        cache_stats["wmts_hits"] += 1
    elif source == "WMS":
        cache_stats["wms_hits"] += 1

def get_cache_stats() -> Dict:
    """Get comprehensive cache statistics"""
    total_hits = cache_stats["hot_hits"] + cache_stats["warm_hits"] + cache_stats["cold_hits"]
    total_misses = cache_stats["cold_misses"]
    hit_rate = total_hits / cache_stats["total_requests"] if cache_stats["total_requests"] > 0 else 0

    # Calculate source breakdown
    wmts_tiles = sum(1 for source in cache_stats["tile_sources"].values() if source == "WMTS")
    wms_tiles = sum(1 for source in cache_stats["tile_sources"].values() if source == "WMS")

    return {
        "hot_cache": {
            "size": len(hot_cache),
            "max_size": hot_cache.maxsize,
            "ttl": hot_cache.ttl
        },
        "warm_cache": {
            "size": len(warm_cache),
            "max_size": warm_cache.maxsize,
            "ttl": warm_cache.ttl
        },
        "cold_cache": {
            "size": len(cold_cache),
            "max_size": cold_cache.maxsize
        },
        "stats": {
            **cache_stats,
            "hit_rate": hit_rate,
            "total_cached_tiles": len(hot_cache) + len(warm_cache) + len(cold_cache),
            "tile_source_breakdown": {
                "wmts_tiles": wmts_tiles,
                "wms_tiles": wms_tiles,
                "wmts_percentage": (wmts_tiles / (wmts_tiles + wms_tiles)) * 100 if (wmts_tiles + wms_tiles) > 0 else 0
            }
        }
    }

def cleanup_expired_tiles():
    """Clean up expired tiles from all caches"""
    # TTLCache automatically handles expiration, but we can force cleanup
    current_time = time.time()
    # The TTLCache handles this internally, but we can monitor
    pass