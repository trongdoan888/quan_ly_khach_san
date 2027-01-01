from rest_framework import generics, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from authentication.permissions import can
from customers.models import Customer
from django.utils import timezone
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework.exceptions import ValidationError
import uuid
from rest_framework.response import Response
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import filters
from django.db.models import Q, Count, Sum
from datetime import datetime, timedelta
from .models import Reservation
from .serializers import ReservationSerializer, ReservationCreateSerializer, AvailabilitySerializer
from rooms.models import Room
from operations.models import BookingConflict
from operations.services import (apply_status, audit, changes, check_discount, check_duplicate, free_rooms, notify,
                                 send_confirmation, snapshot, surcharge_of)


class ReservationListCreateView(generics.ListCreateAPIView):
    permission_classes = [can('reservations')]
    queryset = Reservation.objects.select_related('customer', 'room').all()
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = {'booking_status': ['exact'], 'room': ['exact'], 'customer': ['exact'], 'source': ['exact'],
                        'check_in_date': ['exact', 'gte', 'lte'], 'check_out_date': ['exact', 'gte', 'lte']}
    search_fields = ['reservation_number', 'customer__full_name', 'customer__phone', 'room__room_number', 'ota_booking_id']
    ordering_fields = ['check_in_date', 'created_at']
    ordering = ['-created_at']
    
    def get_serializer_class(self):
        if self.request.method == 'POST':
            return ReservationCreateSerializer
        return ReservationSerializer
    
    def perform_create(self, serializer):
        reservation = serializer.save(created_by=self.request.user)
        announce(reservation, self.request.user)


class ReservationDetailView(generics.RetrieveUpdateDestroyAPIView):
    permission_classes = [can('reservations')]
    queryset = Reservation.objects.select_related('customer', 'room').all()
    serializer_class = ReservationSerializer
    lookup_field = 'reservation_number'
    
    def perform_update(self, serializer):
        old = serializer.instance.booking_status
        old_price = serializer.instance.total_price
        before = snapshot(serializer.instance)
        reservation = serializer.save()
        if reservation.booking_status != old:
            apply_status(reservation, reservation.booking_status)
            if reservation.booking_status == 'confirmed':
                send_confirmation(reservation)
        if reservation.total_price != old_price:
            check_discount(reservation)
        audit(self.request.user, 'update', reservation.pk, changes(before, snapshot(reservation)))
    
    def perform_destroy(self, instance):
        # Only admins can delete reservations
        if self.request.user.role != 'admin':
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied("Only admins can delete reservations")
        number = instance.pk
        instance.delete()
        audit(self.request.user, 'delete', number)


def announce(reservation, user):
    audit(user, 'create', reservation.pk)
    notify('new_booking', f'New booking {reservation.pk} from {reservation.source}')
    check_duplicate(reservation)
    check_discount(reservation)
    if reservation.booking_status == 'confirmed':
        send_confirmation(reservation)


@api_view(['POST'])
@permission_classes([can('reservations')])
def quick_booking(request):
    """UC30: book a free room straight from the room map."""
    try:
        room = Room.objects.get(pk=request.data.get('room'))
        nights = int(request.data.get('nights', 1))
        check_in = datetime.strptime(request.data.get('check_in_date') or str(timezone.localdate()), '%Y-%m-%d').date()
    except (Room.DoesNotExist, ValueError, TypeError):
        raise ValidationError('Choose a room, a date and a number of nights.')
    if not 1 <= nights <= 90 or check_in < timezone.localdate():
        raise ValidationError('Use 1 to 90 nights, starting today or later.')
    if request.data.get('customer'):
        customer = Customer.objects.filter(pk=request.data['customer']).first()
    else:
        name = str(request.data.get('guest_name', '')).strip()[:200]
        code = uuid.uuid4().hex[:12]
        # A temporary profile, completed later on the Customers screen
        customer = name and Customer.objects.create(
            full_name=name, email=f'guest-{code}@no-email.invalid', phone='0000000000', address='-',
            government_id_number=f'TEMP-{code}')
    if not customer:
        raise ValidationError('Enter the guest name.')
    reservation = Reservation(
        reservation_number=f'RES-{code if not request.data.get("customer") else uuid.uuid4().hex[:12]}'.upper(),
        customer=customer, room=room, check_in_date=check_in, check_out_date=check_in + timedelta(days=nights),
        number_of_guests=1, source='walk_in', created_by=request.user)
    try:
        reservation.save()
    except DjangoValidationError as exc:
        raise ValidationError(exc.message_dict)
    announce(reservation, request.user)
    return Response({'reservation_number': reservation.pk}, status=status.HTTP_201_CREATED)


@api_view(['GET'])
@permission_classes([can('rooms')])
def check_availability(request):
    """
    Check room availability for given dates
    """
    check_in = request.query_params.get('check_in_date')
    check_out = request.query_params.get('check_out_date')
    room_id = request.query_params.get('room')
    number_of_guests = request.query_params.get('number_of_guests')
    
    if not check_in or not check_out:
        return Response(
            {"error": "check_in_date and check_out_date are required"},
            status=status.HTTP_400_BAD_REQUEST
        )
    
    try:
        from datetime import datetime
        check_in = datetime.strptime(check_in, '%Y-%m-%d').date()
        check_out = datetime.strptime(check_out, '%Y-%m-%d').date()
    except ValueError:
        return Response(
            {"error": "Invalid date format. Use YYYY-MM-DD"},
            status=status.HTTP_400_BAD_REQUEST
        )
    
    if check_out <= check_in:
        return Response(
            {"error": "Check-out date must be after check-in date."},
            status=status.HTTP_400_BAD_REQUEST
        )
    
    available_rooms = free_rooms(check_in, check_out)
    
    # If a specific room is provided, filter by it
    if room_id:
        available_rooms = available_rooms.filter(id=room_id)
    
    # Filter by number of guests if provided
    if number_of_guests:
        available_rooms = available_rooms.filter(capacity__gte=number_of_guests)
    
    # Serialize the results
    from rooms.serializers import RoomSerializer
    serializer = RoomSerializer(available_rooms, many=True)
    
    return Response({
        "check_in_date": check_in,
        "check_out_date": check_out,
        "available_rooms": serializer.data,
        "total_available": available_rooms.count()
    })


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def reservation_statistics(request):
    """
    Get reservation statistics for dashboard
    """
    from django.utils import timezone
    from rooms.models import Room
    
    today = timezone.localdate()
    
    # Total rooms
    total_rooms = Room.objects.count()
    
    # Available rooms (not in maintenance and not occupied today)
    available_rooms = Room.objects.filter(status='available').count()
    
    # Occupied rooms
    occupied_rooms = Room.objects.filter(status='occupied').count()
    
    # Active reservations (pending, confirmed, or currently staying)
    active_reservations = Reservation.objects.filter(
        booking_status__in=['pending', 'confirmed', 'checked_in']
    ).count()
    
    # Today's check-ins
    today_checkins = Reservation.objects.filter(
        check_in_date=today,
        booking_status__in=['confirmed', 'checked_in', 'checked_out']
    ).count()
    
    # Today's check-outs
    today_checkouts = Reservation.objects.filter(
        check_out_date=today,
        booking_status__in=['confirmed', 'checked_in', 'checked_out']
    ).count()
    
    # Total customers
    from customers.models import Customer
    total_customers = Customer.objects.count()
    
    return Response({
        "pending_conflicts": BookingConflict.objects.filter(status='manual_review').count(),
        "total_rooms": total_rooms,
        "available_rooms": available_rooms,
        "occupied_rooms": occupied_rooms,
        "active_reservations": active_reservations,
        "total_customers": total_customers,
        "today_checkins": today_checkins,
        "today_checkouts": today_checkouts,
        "occupancy_rate": round((occupied_rooms / total_rooms * 100) if total_rooms > 0 else 0, 2)
    })