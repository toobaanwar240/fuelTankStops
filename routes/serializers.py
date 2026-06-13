from rest_framework import serializers


USA_BOUNDS = {
    'min_lat':  24.396308,
    'max_lat':  71.538800,
    'min_lng': -179.148909,
    'max_lng':  -66.885444,
}


def is_within_usa(lat: float, lng: float) -> bool:
    return (
        USA_BOUNDS['min_lat'] <= lat <= USA_BOUNDS['max_lat'] and
        USA_BOUNDS['min_lng'] <= lng <= USA_BOUNDS['max_lng']
    )


class RouteRequestSerializer(serializers.Serializer):
    start = serializers.CharField(
        required=True,
        allow_blank=False,
        max_length=200,
        error_messages={
            'required':  'start location is required.',
            'blank':     'start location cannot be empty.',
            'max_length': 'start location is too long.',
        }
    )
    end = serializers.CharField(
        required=True,
        allow_blank=False,
        max_length=200,
        error_messages={
            'required':  'end location is required.',
            'blank':     'end location cannot be empty.',
            'max_length': 'end location is too long.',
        }
    )

    def validate_start(self, value):
        return value.strip()

    def validate_end(self, value):
        return value.strip()

    def validate(self, data):
        start = data.get('start', '')
        end   = data.get('end',   '')

        if start.lower() == end.lower():
            raise serializers.ValidationError(
                'start and end locations must be different.'
            )

        return data