import django, os
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'route_fuel.settings')
django.setup()

from routes.geocoder import geocode_location
from routes.ors_client import get_route
from routes.fuel_algorithm import find_optimal_fuel_stops
from routes.data_loader import FUEL_DF

start = geocode_location('New York, NY')
end   = geocode_location('Los Angeles, CA')

print('Start:', start)
print('End:',   end)

route = get_route(start, end)
print('Distance:', route['distance_miles'], 'miles')
print('Duration:', route['duration_hours'], 'hours')

result = find_optimal_fuel_stops(
    geometry=route['geometry'],
    total_miles=route['distance_miles'],
    fuel_df=FUEL_DF,
)

print()
print('Total miles:',   result['total_miles'])
print('Total stops:',   len(result['fuel_stops']))
print('Total gallons:', result['total_gallons'])
print('Total cost:  $', result['total_cost'])
print()
for stop in result['fuel_stops']:
    print(
        f"Mile {stop['mile_marker']:6.1f}",
        f"| ${stop['retail_price']}",
        f"| {stop['name']}",
        f"| {stop['city']}, {stop['state']}"
    )