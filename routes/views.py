from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status

from .serializers import RouteRequestSerializer, is_within_usa
from .geocoder import geocode_location
from .ors_client import get_route
from .fuel_algorithm import find_optimal_fuel_stops
from .data_loader import FUEL_DF
from .map_builder import build_geojson, build_html_map
from django.http import HttpResponse
import hashlib
from django.core.cache import cache

CACHE_TIMEOUT = 3600

#generate unique cache key for start and end pair
def get_cache_key(start: str, end: str, prefix: str = 'route') -> str:
    raw = f"{prefix}_{start.lower().strip()}_{end.lower().strip()}"
    return hashlib.md5(raw.encode()).hexdigest()


def get_route_result(start: str, end: str, start_coords: tuple, end_coords: tuple) -> dict:
    cache_key = get_cache_key(start, end)
    cached    = cache.get(cache_key)

    if cached:
        print(f"[cache] Hit for route: {start} → {end}")
        return cached

    print(f"[cache] Miss for route: {start} → {end}. Calculating...")

    # get route from ORS
    route = get_route(start_coords, end_coords)

    # find fuel stops
    result = find_optimal_fuel_stops(
        geometry=route['geometry'],
        total_miles=route['distance_miles'],
        fuel_df=FUEL_DF,
    )

    full_result = {
        'route':  route,
        'result': result,
    }

    cache.set(cache_key, full_result, timeout=CACHE_TIMEOUT)
    print(f"[cache] Cached route: {start} → {end}")
    return full_result

TANK_RANGE_MILES = 500
MPG              = 10


def simplify_geometry(geometry: list, max_points: int = 200) -> list:
    if len(geometry) <= max_points:
        return geometry
    step = len(geometry) // max_points
    simplified = geometry[::step]
    if simplified[-1] != geometry[-1]:
        simplified.append(geometry[-1])
    return simplified


class FuelRouteView(APIView):
    def post(self, request):

        # validate
        serializer = RouteRequestSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {'errors': serializer.errors},
                status=status.HTTP_400_BAD_REQUEST
            )

        start = serializer.validated_data['start']
        end   = serializer.validated_data['end']

        # geocode
        try:
            start_coords = geocode_location(start)
        except ValueError:
            return Response(
                {'error': f'Could not find "{start}". Please enter a valid US city e.g. "New York, NY".'},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            end_coords = geocode_location(end)
        except ValueError:
            return Response(
                {'error': f'Could not find "{end}". Please enter a valid US city e.g. "Los Angeles, CA".'},
                status=status.HTTP_400_BAD_REQUEST
            )

        # usa check
        if not is_within_usa(*start_coords):
            return Response(
                {'error': f'"{start}" is not within the USA.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        if not is_within_usa(*end_coords):
            return Response(
                {'error': f'"{end}" is not within the USA.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            cached_result = get_route_result(start, end, start_coords, end_coords)
        except ValueError as e:
            error_msg = str(e)
            if '403' in error_msg or '401' in error_msg:
                return Response(
                    {'error': 'Routing service authentication failed.'},
                    status=status.HTTP_503_SERVICE_UNAVAILABLE
                )
            if '429' in error_msg:
                return Response(
                    {'error': 'Routing service rate limit reached. Please try again later.'},
                    status=status.HTTP_429_TOO_MANY_REQUESTS
                )
            return Response(
                {'error': f'Could not calculate route: {error_msg}'},
                status=status.HTTP_400_BAD_REQUEST
            )
        except Exception:
            return Response(
                {'error': 'Routing service is currently unavailable.'},
                status=status.HTTP_503_SERVICE_UNAVAILABLE
            )

        route  = cached_result['route']
        result = cached_result['result']

        # short route check
        if route['distance_miles'] < TANK_RANGE_MILES:
            return Response({
                'route': {
                    'start':          start,
                    'end':            end,
                    'distance_miles': route['distance_miles'],
                    'duration_hours': route['duration_hours'],
                },
                'fuel_stops': [],
                'summary': {
                    'total_stops':   0,
                    'total_gallons': round(route['distance_miles'] / MPG, 2),
                    'total_cost':    0,
                    'note':          f'Route is {route["distance_miles"]} miles. No fuel stops needed.',
                },
            })

        if not result['fuel_stops']:
            return Response(
                {'error': 'No fuel stops found along this route.'},
                status=status.HTTP_404_NOT_FOUND
            )

        return Response({
            'route': {
                'start':          start,
                'end':            end,
                'distance_miles': route['distance_miles'],
                'duration_hours': route['duration_hours'],
            },
            'fuel_stops': result['fuel_stops'],
            'summary': {
                'total_stops':   len(result['fuel_stops']),
                'total_gallons': result['total_gallons'],
                'total_cost':    result['total_cost'],
            },
        })


class FuelRouteMapView(APIView):
    def get(self, request):

        start = request.query_params.get('start', '').strip()
        end   = request.query_params.get('end',   '').strip()

        if not start or not end:
            return HttpResponse(
                '<h2 style="font-family:Arial;padding:20px;color:red;">'
                'Error: Please provide both start and end.<br><br>'
                'Example: /api/route/map/?start=New York, NY&end=Los Angeles, CA'
                '</h2>',
                content_type='text/html',
                status=400
            )

        if start.lower() == end.lower():
            return HttpResponse(
                '<h2 style="font-family:Arial;padding:20px;color:red;">'
                'Error: Start and end must be different.'
                '</h2>',
                content_type='text/html',
                status=400
            )

        try:
            start_coords = geocode_location(start)
        except ValueError:
            return HttpResponse(
                f'<h2 style="font-family:Arial;padding:20px;color:red;">'
                f'Error: Could not find "{start}".'
                f'</h2>',
                content_type='text/html',
                status=400
            )

        try:
            end_coords = geocode_location(end)
        except ValueError:
            return HttpResponse(
                f'<h2 style="font-family:Arial;padding:20px;color:red;">'
                f'Error: Could not find "{end}".'
                f'</h2>',
                content_type='text/html',
                status=400
            )

        if not is_within_usa(*start_coords) or not is_within_usa(*end_coords):
            return HttpResponse(
                '<h2 style="font-family:Arial;padding:20px;color:red;">'
                'Error: Both locations must be within the USA.'
                '</h2>',
                content_type='text/html',
                status=400
            )

        try:
            cached_result = get_route_result(start, end, start_coords, end_coords)
        except Exception as e:
            return HttpResponse(
                f'<h2 style="font-family:Arial;padding:20px;color:red;">'
                f'Error: {str(e)}'
                f'</h2>',
                content_type='text/html',
                status=400
            )

        route  = cached_result['route']
        result = cached_result['result']

        html = build_html_map(
            route={**route, 'start': start, 'end': end},
            fuel_stops=result['fuel_stops'],
        )

        return HttpResponse(html, content_type='text/html')