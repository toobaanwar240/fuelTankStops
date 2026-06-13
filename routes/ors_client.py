import requests
import polyline
from django.conf import settings

ORS_URL = 'https://api.openrouteservice.org/v2/directions/driving-car'

def get_route(start_coords: tuple, end_coords: tuple) -> dict:
    # ORS expects [longitude, latitude] order
    start_lng_lat = [start_coords[1], start_coords[0]]
    end_lng_lat   = [end_coords[1],   end_coords[0]]

    headers = {
        'Authorization': settings.ORS_API_KEY,
        'Content-Type':  'application/json',
    }

    body = {
        'coordinates': [start_lng_lat, end_lng_lat],
    }

    resp = requests.post(ORS_URL, json=body, headers=headers, timeout=30)

    if resp.status_code != 200:
        raise ValueError(f"ORS API error {resp.status_code}: {resp.text[:200]}")

    data = resp.json()

    route          = data['routes'][0]
    summary        = route['summary']
    encoded_geometry = route['geometry']

    # decode polyline to list of [lat, lng]
    route_points = polyline.decode(encoded_geometry)

    # convert to miles and hours
    distance_miles = summary['distance'] * 0.000621371
    duration_hours = summary['duration'] / 3600

    return {
        'distance_miles': round(distance_miles, 2),
        'duration_hours': round(duration_hours, 2),
        'geometry':       route_points,
    }