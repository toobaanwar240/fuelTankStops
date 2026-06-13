import requests
from django.core.cache import cache


NOMINATIM_URL = 'https://nominatim.openstreetmap.org/search'


def geocode_location(location: str) -> tuple:
    # check cache first
    cache_key = f"geocode_{location.lower().strip().replace(' ', '_').replace(',', '')}"
    cached    = cache.get(cache_key)
    if cached:
        print(f"[geocoder] Cache hit: {location}")
        return cached

    try:
        resp = requests.get(
            NOMINATIM_URL,
            params={
                'q':            f"{location}, USA",
                'format':       'json',
                'limit':        1,
                'countrycodes': 'us',
            },
            headers={'User-Agent': 'FuelRouteApp/1.0'},
            timeout=10,
        )
        data = resp.json()
        if not data:
            raise ValueError(f"Location not found: {location}")

        result = (float(data[0]['lat']), float(data[0]['lon']))

        # cache for 24 hours
        cache.set(cache_key, result, timeout=86400)
        print(f"[geocoder] Geocoded and cached: {location}")
        return result

    except Exception as e:
        raise ValueError(f"Could not geocode '{location}': {str(e)}")