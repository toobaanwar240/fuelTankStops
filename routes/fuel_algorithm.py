import math
import numpy as np
import pandas as pd

TANK_RANGE_MILES   = 500
MPG                = 10
ROUTE_BUFFER_MILES = 5
TANK_CAPACITY      = TANK_RANGE_MILES / MPG

def haversine(lat1, lon1, lat2, lon2) -> float:
    #Calculate distance in miles between two lat/lng points.
    R = 3958.8
    lat1, lon1, lat2, lon2 = map(math.radians, [lat1, lon1, lat2, lon2])
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    a = math.sin(dlat/2)**2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon/2)**2
    return R * 2 * math.asin(math.sqrt(a))

def build_route_miles(geometry: list) -> list:
    miles = [0.0]
    for i in range(1, len(geometry)):
        lat1, lon1 = geometry[i-1]
        lat2, lon2 = geometry[i]
        segment_miles = haversine(lat1, lon1, lat2, lon2)
        miles.append(miles[-1] + segment_miles)
    return miles

def filter_stops_near_route(
    fuel_df: pd.DataFrame,
    geometry: list,
    route_miles: list,
) -> pd.DataFrame:
    lats = [pt[0] for pt in geometry]
    lngs = [pt[1] for pt in geometry]

    # bounding box with buffer (1 degree ≈ 69 miles)
    buffer_deg = ROUTE_BUFFER_MILES / 69.0
    min_lat = min(lats) - buffer_deg
    max_lat = max(lats) + buffer_deg
    min_lng = min(lngs) - buffer_deg
    max_lng = max(lngs) + buffer_deg

    # fast bounding box filter
    bbox_mask = (
        (fuel_df['latitude']  >= min_lat) &
        (fuel_df['latitude']  <= max_lat) &
        (fuel_df['longitude'] >= min_lng) &
        (fuel_df['longitude'] <= max_lng)
    )
    candidates = fuel_df[bbox_mask].copy()
    print(f"[algorithm] Bounding box candidates: {len(candidates)}")

    # convert geometry to numpy for fast distance calc
    route_arr = np.array(geometry)  # shape (N, 2)

    # for each candidate stop find distance to nearest route point
    nearby = []
    for _, stop in candidates.iterrows():
        stop_lat = stop['latitude']
        stop_lng = stop['longitude']

        # vectorized distance to all route points
        dlat = np.radians(route_arr[:, 0] - stop_lat)
        dlng = np.radians(route_arr[:, 1] - stop_lng)
        lat1 = math.radians(stop_lat)
        lat2_arr = np.radians(route_arr[:, 0])

        a = (np.sin(dlat/2)**2 +
             np.cos(lat1) * np.cos(lat2_arr) * np.sin(dlng/2)**2)
        distances = 3958.8 * 2 * np.arcsin(np.sqrt(a))

        # find closest route point
        nearest_idx   = int(np.argmin(distances))
        nearest_dist  = float(distances[nearest_idx])
        nearest_miles = route_miles[nearest_idx]

        if nearest_dist <= ROUTE_BUFFER_MILES:
            nearby.append({
                **stop.to_dict(),
                'nearest_route_dist':  round(nearest_dist, 2),
                'mile_marker':         round(nearest_miles, 2),
            })

    result = pd.DataFrame(nearby)
    print(f"[algorithm] Stops within {ROUTE_BUFFER_MILES} miles of route: {len(result)}")
    return result

def select_fuel_stops(
    nearby_stops: pd.DataFrame,
    total_miles:  float,
) -> list:
    if nearby_stops.empty:
        return []

    # sort stops by mile marker
    stops = nearby_stops.sort_values('mile_marker').reset_index(drop=True)

    selected  = []
    current_mile = 0.0

    while current_mile < total_miles:
        window_end = current_mile + TANK_RANGE_MILES
        if window_end >= total_miles:
            break

        # find all stops reachable in this window
        window_stops = stops[
            (stops['mile_marker'] > current_mile) &
            (stops['mile_marker'] <= window_end)
        ]

        if window_stops.empty:
            # no stops in window — move forward and try again
            current_mile = window_end
            continue

        # pick cheapest stop in window
        best_stop = window_stops.loc[window_stops['retail_price'].idxmin()]

        # calculate gallons needed to reach this stop
        miles_to_stop = best_stop['mile_marker'] - current_mile
        gallons_used  = miles_to_stop / MPG
        gallons_added = TANK_CAPACITY - (TANK_CAPACITY - gallons_used)
        cost          = round(gallons_added * best_stop['retail_price'], 2)

        selected.append({
            'name':         best_stop['name'],
            'address':      best_stop.get('address', ''),
            'city':         best_stop['city'].title(),
            'state':        best_stop['state'],
            'latitude':     best_stop['latitude'],
            'longitude':    best_stop['longitude'],
            'retail_price': round(float(best_stop['retail_price']), 3),
            'mile_marker':  round(float(best_stop['mile_marker']), 1),
            'gallons':      round(gallons_added, 2),
            'stop_cost':    cost,
        })

        current_mile = best_stop['mile_marker']

    return selected



def calculate_total_cost(fuel_stops: list, total_miles: float) -> dict:
    if not fuel_stops:
        return {'total_cost': 0, 'total_gallons': 0}

    total_cost    = sum(stop['stop_cost'] for stop in fuel_stops)
    total_gallons = sum(stop['gallons']   for stop in fuel_stops)

    last_stop_mile   = fuel_stops[-1]['mile_marker']
    last_leg_miles   = total_miles - last_stop_mile
    last_leg_gallons = last_leg_miles / MPG
    last_leg_cost    = round(last_leg_gallons * fuel_stops[-1]['retail_price'], 2)

    total_cost    += last_leg_cost
    total_gallons += last_leg_gallons

    return {
        'total_cost':    round(total_cost, 2),
        'total_gallons': round(total_gallons, 2),
    }


# ── main entry point ──────────────────────────────────────────────────────────
def find_optimal_fuel_stops(
    geometry:    list,
    total_miles: float,
    fuel_df:     pd.DataFrame,
) -> dict:
    print(f"[algorithm] Finding fuel stops for {total_miles} mile route...")

    route_miles = build_route_miles(geometry)
    nearby_stops = filter_stops_near_route(fuel_df, geometry, route_miles)
    fuel_stops = select_fuel_stops(nearby_stops, total_miles)
    cost_summary = calculate_total_cost(fuel_stops, total_miles)

    print(f"[algorithm] Selected {len(fuel_stops)} fuel stops")
    print(f"[algorithm] Total cost: ${cost_summary['total_cost']}")

    return {
        'fuel_stops':    fuel_stops,
        'total_cost':    cost_summary['total_cost'],
        'total_gallons': cost_summary['total_gallons'],
        'total_miles':   round(total_miles, 2),
    }