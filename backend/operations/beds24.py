"""Beds24 API V2 (https://beds24.com/api/v2/apiV2.yaml).

The webhook only tells us which booking changed; the details are always fetched from the API,
so nothing in the webhook body is trusted.
"""
import hmac
import json
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.conf import settings
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from . import models, services

STATUSES = ['confirmed', 'new', 'request', 'cancelled']  # "black" (blocked dates) and "inquiry" are not bookings


def _call(path, headers, params=None):
    url = settings.BEDS24_API_URL + path + ('?' + urlencode(params, doseq=True) if params else '')
    with urlopen(Request(url, headers={'accept': 'application/json', **headers}), timeout=20) as response:
        return json.load(response)


def exchange_invite_code(code):
    """A one-time invite code (valid 24 hours) becomes the long-lived refresh token."""
    return _call('/authentication/setup', {'code': code, 'deviceName': 'parkside-pms'})['refreshToken']


class Beds24Client:
    def __init__(self, config):
        self.config = config
        self._token = None

    def _get(self, path, params):
        if not self._token:
            self._token = _call('/authentication/token', {'refreshToken': self.config.api_key})['token']
        data, page = [], 1
        while True:
            body = _call(path, {'token': self._token}, {**params, 'page': page})
            data += body.get('data') or []
            if not (body.get('pages') or {}).get('nextPageExists') or page >= 50:
                return data
            page += 1

    def room_types(self):
        """{Beds24 roomId: name}. The names must match the room types of this system."""
        properties = self._get('/properties', {'id': self.config.hotel_id, 'includeAllRooms': 'true'})
        return {room['id']: room.get('name', '') for p in properties for room in p.get('roomTypes') or []}

    def fetch_bookings(self, booking_id=None):
        params = {'propertyId': self.config.hotel_id, 'status': STATUSES}
        if booking_id:
            params['id'] = booking_id
        bookings = self._get('/bookings', params)
        names = self.room_types() if bookings else {}
        return [self._convert(b, names) for b in bookings]

    @staticmethod
    def _convert(b, names):
        """A Beds24 booking in the shape services.sync_booking_from_ota() reads."""
        name = f"{b.get('firstName') or ''} {b.get('lastName') or ''}".strip()
        return {
            'ota_booking_id': str(b['id']),
            'check_in_date': b.get('arrival'),
            'check_out_date': b.get('departure'),
            'number_of_guests': max((b.get('numAdult') or 0) + (b.get('numChild') or 0), 1),
            'room_type': names.get(b.get('roomId')) or f"Beds24 room {b.get('roomId')}",
            'guest_name': name or f"Beds24 guest {b['id']}",
            'guest_email': b.get('email') or f"beds24-{b['id']}@no-email.invalid",
            'guest_phone': (b.get('mobile') or b.get('phone') or '')[:20],
            'price': b.get('price') or None,
            'cancelled': b.get('status') == 'cancelled',
        }


@api_view(['POST'])
@authentication_classes([])
@permission_classes([AllowAny])
def webhook(request):
    config = models.OTAConfig.objects.filter(source='beds24', enabled=True).first()
    key = request.headers.get('X-Webhook-Key', '')
    if not config or not config.webhook_secret or not hmac.compare_digest(key.encode(), config.webhook_secret.encode()):
        models.SyncLog.objects.create(source='beds24', status='failed', message='Bad webhook key')
        return Response({'error': 'Invalid key'}, status=401)
    try:
        booking_id = int(request.data['booking']['id'])
    except (KeyError, TypeError, ValueError):
        return Response({'error': 'No booking id'}, status=400)
    try:
        found = Beds24Client(config).fetch_bookings(booking_id)
    except Exception as exc:  # network, credentials or an unexpected answer: say so, Beds24 shows the error
        models.SyncLog.objects.create(source='beds24', ota_booking_id=str(booking_id), status='failed',
                                      message=str(exc)[:500])
        services.notify('sync_failed', f'beds24 {booking_id}: {exc}')
        return Response({'error': 'Could not read the booking from Beds24'}, status=502)
    return Response({'result': [services.sync_booking_from_ota('beds24', data) for data in found]})
