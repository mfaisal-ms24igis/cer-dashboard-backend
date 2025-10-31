import math
from typing import Tuple

def tile_to_bbox(z: int, x: int, y: int) -> Tuple[float, float, float, float]:
    """
    Convert TMS tile coordinates to Web Mercator bbox.
    """
    n = 2.0 ** z
    lon_min = (x / n) * 360.0 - 180.0
    lat_max = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / n))))
    lon_max = ((x + 1) / n) * 360.0 - 180.0
    lat_min = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (y + 1) / n))))
    return lon_min, lat_min, lon_max, lat_max

def latlon_to_webmercator(lon: float, lat: float) -> Tuple[float, float]:
    """
    Convert lat/lon to Web Mercator coordinates.
    """
    x = lon * 20037508.34 / 180.0
    y = math.log(math.tan((90.0 + lat) * math.pi / 360.0)) / (math.pi / 180.0)
    y = y * 20037508.34 / 180.0
    return x, y

def bbox_to_webmercator_bbox(bbox: Tuple[float, float, float, float]) -> Tuple[float, float, float, float]:
    """
    Convert lat/lon bbox to Web Mercator bbox.
    """
    lon_min, lat_min, lon_max, lat_max = bbox
    x_min, y_min = latlon_to_webmercator(lon_min, lat_min)
    x_max, y_max = latlon_to_webmercator(lon_max, lat_max)
    return x_min, y_min, x_max, y_max

def bbox_to_wms_bbox(bbox: Tuple[float, float, float, float]) -> str:
    """
    Convert bbox to WMS bbox string.
    """
    return f"{bbox[0]},{bbox[1]},{bbox[2]},{bbox[3]}"