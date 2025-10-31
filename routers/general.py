from fastapi import APIRouter, Response, Request
from fastapi.responses import JSONResponse
import requests
from utils.cache import get_cached_tile, set_cached_tile
from utils.tile_utils import tile_to_bbox, bbox_to_wms_bbox, bbox_to_webmercator_bbox
from config import (
    GEOSERVER_BASE_URL,
    WORKSPACE,
    GEOSERVER_USER,
    GEOSERVER_PASS
)

router = APIRouter()

# GeoServer configuration
GEOSERVER_BASE_URL = GEOSERVER_BASE_URL
WORKSPACE = WORKSPACE
GEOSERVER_USER = GEOSERVER_USER
GEOSERVER_PASS = GEOSERVER_PASS


@router.get("/tiles/{layer_group}/{z}/{x}/{y}.png")
async def get_tile(layer_group: str, z: int, x: int, y: int):
    """
    Get cached tile for a layer group with intelligent caching and performance optimization.
    Generic tile serving endpoint used across all dashboards.
    Uses WMTS from GeoWebCache when available, falls back to WMS rendering.
    """
    cache_key = f"pk_power_{layer_group}_{z}_{x}_{y}"

    # Determine cache priority based on zoom level and layer type
    if z >= 12:  # High detail zoom levels
        priority = "high"
    elif z >= 8:  # Medium detail
        priority = "medium"
    else:  # Low detail, overview tiles
        priority = "normal"

    cached = get_cached_tile(cache_key)
    if cached:
        return Response(
            content=cached,
            media_type="image/png",
            headers={
                "Cache-Control": "public, max-age=7200, s-maxage=3600",  # Browser cache for 2 hours, CDN cache for 1 hour
                "X-Cache": "HIT",
                "X-Cache-Priority": priority,
                "X-Tile-Source": "CACHE",
            }
        )

    # Try WMTS first (from GeoWebCache)
    wmts_url = f"{GEOSERVER_BASE_URL}/gwc/service/wmts"
    wmts_params = {
        "REQUEST": "GetTile",
        "SERVICE": "WMTS",
        "VERSION": "1.0.0",
        "LAYER": f"{WORKSPACE}:{layer_group}",
        "STYLE": "",
        "TILEMATRIX": f"EPSG:900913:{z}",
        "TILEMATRIXSET": "EPSG:900913",
        "FORMAT": "image/png",
        "TILECOL": str(x),
        "TILEROW": str(y)
    }

    try:
        # Use session for connection pooling and better performance
        import requests
        session = requests.Session()
        session.timeout = (5, 10)  # Connect timeout: 5s, read timeout: 10s

        response = session.get(wmts_url, params=wmts_params, timeout=session.timeout)
        if response.status_code == 200:
            tile_data = response.content
            # Cache with appropriate priority
            set_cached_tile(cache_key, tile_data, priority, "WMTS")
            return Response(
                content=tile_data,
                media_type="image/png",
                headers={
                    "Cache-Control": "public, max-age=7200, s-maxage=3600",
                    "X-Cache": "MISS",
                    "X-Cache-Priority": priority,
                    "X-Tile-Source": "WMTS",
                }
            )
    except requests.RequestException:
        # WMTS failed, fall back to WMS
        pass

    # Fallback to WMS rendering
    try:
        bbox = tile_to_bbox(z, x, y)
        webmercator_bbox = bbox_to_webmercator_bbox(bbox)
        wms_bbox = bbox_to_wms_bbox(webmercator_bbox)

        # Optimize tile size based on zoom level for maximum performance
        if z >= 14:
            # Ultra high quality for very detailed zoom
            width, height = 1024, 1024
        elif z >= 12:
            # High quality for detailed zoom
            width, height = 512, 512
        elif z >= 10:
            # Medium quality for overview
            width, height = 256, 256
        elif z >= 6:
            # Low quality for regional view
            width, height = 128, 128
        else:
            # Minimal quality for global view (fastest loading)
            width, height = 64, 64

        wms_params = {
            "service": "WMS",
            "version": "1.3.0",
            "request": "GetMap",
            "layers": f"{WORKSPACE}:{layer_group}",
            "bbox": wms_bbox,
            "crs": "EPSG:3857",
            "width": str(width),
            "height": str(height),
            "format": "image/png",
            "transparent": "true",
            "styles": "",  # Use default style
            "format_options": "antialias:speed;dpi:72;quantizer:octree",  # Optimized for speed
            "tiled": "true",  # Enable tiling for better performance
            "tilesorigin": "-20037508.3427892,-20037508.3427892",  # Standard Web Mercator origin
        }

        response = requests.get(f"{GEOSERVER_BASE_URL}/PK_POWER/ows", params=wms_params, timeout=15)
        response.raise_for_status()
        tile_data = response.content

        # Cache with appropriate priority
        set_cached_tile(cache_key, tile_data, priority, "WMS")

        return Response(
            content=tile_data,
            media_type="image/png",
            headers={
                "Cache-Control": "public, max-age=7200, s-maxage=3600",
                "X-Cache": "MISS",
                "X-Cache-Priority": priority,
                "X-Tile-Source": "WMS",
            }
        )
    except requests.RequestException as e:
        # Return a transparent 256x256 PNG tile on error to prevent map breakage
        # This is a minimal transparent PNG
        transparent_tile = b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x01\x00\x00\x00\x01\x00\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\nIDATx\x9cc\xf8\x00\x00\x00\x01\x00\x01\x00\x00\x00\x00IEND\xaeB`\x82'
        return Response(
            content=transparent_tile,
            media_type="image/png",
            status_code=200,
            headers={"X-Error": str(e), "X-Tile-Source": "ERROR"}
        )


