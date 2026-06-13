from django.urls import path
from rest_framework.views import APIView

from .views import FuelRouteView, FuelRouteMapView

urlpatterns = [
       path('route/',FuelRouteView.as_view(),name = 'fuel_route'),
       path('route/map/',  FuelRouteMapView.as_view(),  name='fuel-route-map'),
]