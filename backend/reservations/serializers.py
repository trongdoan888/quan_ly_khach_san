from rest_framework import serializers
from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied
from operations.services import commission, price_stay
from .models import Reservation
from rooms.serializers import RoomSerializer
from customers.serializers import CustomerSerializer


class ReservationSerializer(serializers.ModelSerializer):
    customer_details = CustomerSerializer(source='customer', read_only=True)
    room_details = RoomSerializer(source='room', read_only=True)
    room_number = serializers.CharField(source='room.room_number', read_only=True)
    customer_name = serializers.CharField(source='customer.full_name', read_only=True)
    
    class Meta:
        model = Reservation
        fields = [
            'reservation_number', 'customer', 'customer_details', 'customer_name',
            'room', 'room_details', 'room_number', 'check_in_date', 'check_out_date',
            'number_of_guests', 'booking_status', 'source', 'contract', 'ota_booking_id',
            'total_price', 'commission_amount', 'created_at', 'updated_at'
        ]
        read_only_fields = ['reservation_number', 'ota_booking_id', 'commission_amount', 'created_at', 'updated_at']
    
    def validate(self, attrs):
        user = self.context['request'].user
        old = self.instance
        status = attrs.get('booking_status', old.booking_status if old else 'pending')
        if not old and status not in ('pending', 'confirmed'):
            raise serializers.ValidationError({"booking_status": "New bookings start as pending or confirmed."})
        if old and status != old.booking_status:
            if status not in Reservation.TRANSITIONS.get(old.booking_status, []):
                raise serializers.ValidationError(
                    {"booking_status": f"Cannot change {old.booking_status} to {status}."})
            if old.booking_status == 'checked_in' and status == 'cancelled' and user.role not in ('fom', 'admin'):
                raise PermissionDenied("Cancelling after check-in needs FOM approval.")
            if status == 'checked_in' and old.check_in_date > timezone.localdate():
                raise serializers.ValidationError({"booking_status": "Too early to check in."})
        
        price = attrs.get('total_price')
        if price is not None and (not old or price != old.total_price) and user.role not in ('fom', 'admin'):
            raise PermissionDenied("Changing the price needs FOM approval.")
        
        # Let the model run the booking rules on a copy
        obj = Reservation.objects.get(pk=old.pk) if old else Reservation()
        for key, value in attrs.items():
            setattr(obj, key, value)
        try:
            obj.clean()
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.message_dict)
        
        stay_changed = not old or any(
            getattr(obj, f) != getattr(old, f) for f in ('room', 'check_in_date', 'check_out_date', 'source', 'contract'))
        if price is None and stay_changed and obj.room:
            attrs['total_price'] = price_stay(obj.room, obj.check_in_date, obj.check_out_date)
        total = attrs.get('total_price', obj.total_price)
        if total is not None and (stay_changed or price is not None):
            attrs['commission_amount'] = commission(obj.source, total, obj.check_in_date, obj.contract)
        return attrs


class ReservationCreateSerializer(ReservationSerializer):
    class Meta(ReservationSerializer.Meta):
        fields = ReservationSerializer.Meta.fields
    
    def create(self, validated_data):
        # Generate reservation number
        import uuid
        validated_data['reservation_number'] = f"RES-{uuid.uuid4().hex[:12].upper()}"
        return super().create(validated_data)


class AvailabilitySerializer(serializers.Serializer):
    room = serializers.IntegerField(required=False, allow_null=True)
    check_in_date = serializers.DateField()
    check_out_date = serializers.DateField()
    number_of_guests = serializers.IntegerField(required=False, allow_null=True)