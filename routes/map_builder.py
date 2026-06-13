import json
from django.template.loader import render_to_string

def build_geojson(route: dict, fuel_stops: list) -> dict:
    features = []

    route_coordinates = [[pt[1], pt[0]] for pt in route['geometry']]

    features.append({
        'type': 'Feature',
        'geometry': {
            'type':        'LineString',
            'coordinates': route_coordinates,
        },
        'properties': {
            'type':           'route',
            'description':    f"Route from {route['start']} to {route['end']}",
            'distance_miles': route['distance_miles'],
            'duration_hours': route['duration_hours'],
        }
    })

    features.append({
        'type': 'Feature',
        'geometry': {
            'type':        'Point',
            'coordinates': route_coordinates[0],
        },
        'properties': {
            'type':  'start',
            'label': f"Start: {route['start']}",
        }
    })

    features.append({
        'type': 'Feature',
        'geometry': {
            'type':        'Point',
            'coordinates': route_coordinates[-1],
        },
        'properties': {
            'type':  'end',
            'label': f"End: {route['end']}",
        }
    })

    for i, stop in enumerate(fuel_stops, 1):
        features.append({
            'type': 'Feature',
            'geometry': {
                'type':        'Point',
                'coordinates': [stop['longitude'], stop['latitude']],
            },
            'properties': {
                'type':         'fuel_stop',
                'stop_number':  i,
                'name':         stop['name'],
                'city':         stop['city'],
                'state':        stop['state'],
                'retail_price': stop['retail_price'],
                'mile_marker':  stop['mile_marker'],
                'gallons':      stop['gallons'],
                'stop_cost':    stop['stop_cost'],
            }
        })

    return {'type': 'FeatureCollection', 'features': features}


def build_html_map(route: dict, fuel_stops: list) -> str:
    geometry = route['geometry']
    step     = max(1, len(geometry) // 500)
    route_coords = [[pt[0], pt[1]] for pt in geometry[::step]]

    if route_coords[-1] != list(geometry[-1]):
        route_coords.append([geometry[-1][0], geometry[-1][1]])

    mid_idx       = len(route_coords) // 2
    total_cost    = sum(s['stop_cost'] for s in fuel_stops)
    total_gallons = sum(s['gallons']   for s in fuel_stops)

    context = {
        'route':         route,
        'fuel_stops':    fuel_stops,
        'route_coords':  json.dumps(route_coords),
        'stops_json':    json.dumps([
            {
                'lat':         s['latitude'],
                'lng':         s['longitude'],
                'name':        s['name'],
                'city':        s['city'],
                'state':       s['state'],
                'price':       s['retail_price'],
                'mile_marker': s['mile_marker'],
                'gallons':     s['gallons'],
                'cost':        s['stop_cost'],
                'stop_number': i + 1,
            }
            for i, s in enumerate(fuel_stops)
        ]),
        'center_lat':    route_coords[mid_idx][0],
        'center_lng':    route_coords[mid_idx][1],
        'start_lat':     route_coords[0][0],
        'start_lng':     route_coords[0][1],
        'end_lat':       route_coords[-1][0],
        'end_lng':       route_coords[-1][1],
        'total_cost':    round(total_cost, 2),
        'total_gallons': round(total_gallons, 1),
    }

    return render_to_string('routes/map.html', context)