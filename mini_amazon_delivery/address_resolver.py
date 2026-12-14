"""Feature 1: address resolution.

Order of resolution:
  1. Predefined sample addresses (always available, no internet needed).
  2. Optional online geocoding with geopy (only if use_geocoder=True and the
     geopy package is installed). Failures silently fall back to step 1's result.
Optionally each result gets an H3 cell id (geographic grouping) if the `h3`
package is installed; otherwise "h3_cell" is None and everything still works.
"""
import math
import re

from data.sample_data import LOCATIONS, SAMPLE_ADDRESSES

MIN_ADDRESS_LENGTH = 5
MAX_ADDRESS_LENGTH = 200
H3_RESOLUTION = 8
MAX_NODE_DISTANCE_KM = 60  # geocoded points farther than this from every node are rejected


class AddressError(ValueError):
    """Raised when an address is invalid or cannot be resolved."""


def normalize_address(address):
    """Lowercase, drop commas/periods/semicolons and collapse spaces.

    The result is the 'address_key' used for lookups and duplicate checks.
    """
    if not isinstance(address, str):
        raise AddressError("Address must be text.")
    cleaned = re.sub(r"[,.;]", " ", address)
    return re.sub(r"\s+", " ", cleaned).strip().lower()


def clean_display(address):
    """Trim and collapse whitespace but keep the user's wording and case."""
    return re.sub(r"\s+", " ", address).strip()


def validate_address_text(address):
    """Basic format checks. Raises AddressError with a readable message."""
    if not isinstance(address, str) or not address.strip():
        raise AddressError("Address is required.")
    text = clean_display(address)
    if len(text) < MIN_ADDRESS_LENGTH:
        raise AddressError(f"Address is too short (minimum {MIN_ADDRESS_LENGTH} characters).")
    if len(text) > MAX_ADDRESS_LENGTH:
        raise AddressError(f"Address is too long (maximum {MAX_ADDRESS_LENGTH} characters).")
    if not re.search(r"[^\W\d_]", text):
        raise AddressError("Address must contain letters.")
    if not re.fullmatch(r"[\w\s,.\-/#'&()]+", text):
        raise AddressError("Address contains invalid characters.")
    return text


# normalized address -> sample record (O(1) average lookup)
_SAMPLE_INDEX = {normalize_address(a["address"]): a for a in SAMPLE_ADDRESSES}


def list_sample_addresses():
    """Return the predefined addresses (copies) for display in the UI."""
    return [dict(a) for a in SAMPLE_ADDRESSES]


def haversine_km(lat1, lon1, lat2, lon2):
    """Great-circle distance between two lat/lon points in km."""
    r = 6371.0088
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = p2 - p1
    dlmb = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlmb / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def nearest_node(lat, lon):
    """Return (node_name, distance_km) of the closest graph location. O(V)."""
    best = min(
        ((name, haversine_km(lat, lon, la, lo)) for name, (la, lo) in LOCATIONS.items()),
        key=lambda item: (item[1], item[0]),  # name breaks exact ties deterministically
    )
    return best


def h3_cell(lat, lon, resolution=H3_RESOLUTION):
    """Optional H3 cell id. Returns None if the h3 package is missing or fails."""
    try:
        import h3
    except ImportError:
        return None
    try:
        if hasattr(h3, "latlng_to_cell"):  # h3 v4
            return h3.latlng_to_cell(lat, lon, resolution)
        return h3.geo_to_h3(lat, lon, resolution)  # h3 v3
    except Exception:
        return None


def geocode_online(address):
    """Optional online lookup (geopy + Nominatim). Returns (lat, lon) or None."""
    try:
        from geopy.geocoders import Nominatim
    except ImportError:
        return None
    try:
        geolocator = Nominatim(user_agent="mini-delivery-route-planner", timeout=5)
        location = geolocator.geocode(address)
        if location is None:
            return None
        return location.latitude, location.longitude
    except Exception:
        return None


def resolve_address(address, use_geocoder=False):
    """Resolve an address to coordinates and a graph node.

    Returns a dict: address, address_key, latitude, longitude, node, source, h3_cell.
    Raises AddressError for invalid or unknown addresses.
    """
    text = validate_address_text(address)
    key = normalize_address(text)

    record = _SAMPLE_INDEX.get(key)
    if record is not None:
        return {
            "address": record["address"],
            "address_key": key,
            "latitude": record["latitude"],
            "longitude": record["longitude"],
            "node": record["node"],
            "source": "sample",
            "h3_cell": h3_cell(record["latitude"], record["longitude"]),
        }

    if use_geocoder:
        coords = geocode_online(text)
        if coords is not None:
            lat, lon = coords
            node, dist = nearest_node(lat, lon)
            if dist > MAX_NODE_DISTANCE_KM:
                raise AddressError(
                    f"Address '{text}' is outside the delivery area "
                    f"(nearest location is {dist:.0f} km away)."
                )
            return {
                "address": text,
                "address_key": key,
                "latitude": lat,
                "longitude": lon,
                "node": node,
                "source": "geocoder",
                "h3_cell": h3_cell(lat, lon),
            }

    raise AddressError(
        f"Address '{text}' is not recognised. Use one of the known sample addresses."
    )
