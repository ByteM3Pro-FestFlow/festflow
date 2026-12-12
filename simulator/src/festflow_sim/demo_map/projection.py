"""Local metres <-> WGS84.

A local tangent-plane approximation around the anchor, using the WGS84 radii of
curvature at the anchor latitude. Over a site under 1 km the error stays within
a couple of centimetres, far under GPS noise.
"""

from __future__ import annotations

import math

from .model import Anchor, Point

_WGS84_A = 6378137.0
_WGS84_E2 = 6.69437999014e-3


def _radii(lat_deg: float) -> tuple[float, float]:
    """Meridional (north-south) and prime-vertical (east-west) radii of curvature."""
    sin_lat = math.sin(math.radians(lat_deg))
    w = math.sqrt(1.0 - _WGS84_E2 * sin_lat * sin_lat)
    return _WGS84_A * (1.0 - _WGS84_E2) / (w * w * w), _WGS84_A / w


def to_wgs84(anchor: Anchor, point: Point) -> tuple[float, float]:
    """Local (x, y) in metres -> (lon, lat) in degrees."""
    dx = point[0] - anchor.local_m[0]
    dy = point[1] - anchor.local_m[1]
    theta = math.radians(anchor.bearing_deg)
    east = dx * math.cos(theta) + dy * math.sin(theta)
    north = -dx * math.sin(theta) + dy * math.cos(theta)
    meridional, prime_vertical = _radii(anchor.lat)
    lat = anchor.lat + math.degrees(north / meridional)
    lon = anchor.lon + math.degrees(east / (prime_vertical * math.cos(math.radians(anchor.lat))))
    return (lon, lat)


def to_local(anchor: Anchor, lon: float, lat: float) -> Point:
    """(lon, lat) in degrees -> local (x, y) in metres. Inverse of `to_wgs84`."""
    meridional, prime_vertical = _radii(anchor.lat)
    north = math.radians(lat - anchor.lat) * meridional
    east = math.radians(lon - anchor.lon) * prime_vertical * math.cos(math.radians(anchor.lat))
    theta = math.radians(anchor.bearing_deg)
    dx = east * math.cos(theta) - north * math.sin(theta)
    dy = east * math.sin(theta) + north * math.cos(theta)
    return (anchor.local_m[0] + dx, anchor.local_m[1] + dy)
