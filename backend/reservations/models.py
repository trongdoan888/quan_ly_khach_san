from django.conf import settings
from django.db import models
from django.core.exceptions import ValidationError
from django.utils import timezone
from rooms.models import Room
from customers.models import Customer
from operations.models import SOURCE_CHOICES


class Reservation(models.Model):
    BOOKING_STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('confirmed', 'Confirmed'),
        ('checked_in', 'Checked in'),
        ('checked_out', 'Checked out'),
        ('cancelled', 'Cancelled'),
        ('no_show', 'No show'),
    ]
    ACTIVE = ['pending', 'confirmed', 'checked_in', 'checked_out']
    TRANSITIONS = {
        'pending': ['confirmed', 'cancelled'],
        'confirmed': ['checked_in', 'cancelled', 'no_show'],
        'checked_in': ['checked_out', 'cancelled'],
    }
    
    reservation_number = models.CharField(max_length=20, unique=True, primary_key=True)
    customer = models.ForeignKey(Customer, on_delete=models.SET_NULL, null=True, blank=True, related_name='reservations')
    room = models.ForeignKey(Room, on_delete=models.SET_NULL, null=True, blank=True, related_name='reservations')
    check_in_date = models.DateField()
    check_out_date = models.DateField()
    number_of_guests = models.IntegerField()
    booking_status = models.CharField(max_length=20, choices=BOOKING_STATUS_CHOICES, default='pending')
    source = models.CharField(max_length=20, choices=SOURCE_CHOICES, default='walk_in')
    ota_booking_id = models.CharField(max_length=100, blank=True)
    contract = models.ForeignKey('operations.Contract', on_delete=models.PROTECT, null=True, blank=True)
    total_price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    commission_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    extra_adults = models.PositiveSmallIntegerField(default=0)
    extra_children = models.PositiveSmallIntegerField(default=0)
    extra_beds = models.PositiveSmallIntegerField(default=0)
    airport_transfer = models.CharField(max_length=10, blank=True, choices=[
        ('pickup4', 'Pick-up, 4 seats'), ('dropoff4', 'Drop-off, 4 seats'),
        ('pickup7', 'Pick-up, 7 seats'), ('dropoff7', 'Drop-off, 7 seats')])
    surcharge = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    cancel_reason = models.CharField(max_length=300, blank=True)
    cancel_fee = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        db_table = 'reservations'
        verbose_name = 'Reservation'
        verbose_name_plural = 'Reservations'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['reservation_number']),
            models.Index(fields=['customer']),
            models.Index(fields=['room']),
            models.Index(fields=['check_in_date', 'check_out_date']),
            models.Index(fields=['booking_status']),
        ]
    
    def __str__(self):
        return f"Reservation {self.reservation_number} - {self.customer.full_name}"
    
    def clean(self):
        # Validate check-out date is after check-in date
        if self.check_out_date <= self.check_in_date:
            raise ValidationError({"check_out_date": "Check-out date must be after check-in date."})
        
        # Availability only matters while the booking still holds a room
        if not self.room or self.booking_status not in ('pending', 'confirmed', 'checked_in'):
            return
        
        # Status-only changes (check-in, confirm) must not be re-validated
        old = Reservation.objects.filter(pk=self.pk).first()
        if old and old.booking_status in self.ACTIVE and all(
                getattr(old, f) == getattr(self, f) for f in
                ('room_id', 'check_in_date', 'check_out_date', 'number_of_guests', 'contract_id')):
            return
        
        if self.number_of_guests > self.room.capacity:
            raise ValidationError({"number_of_guests": f"Number of guests cannot exceed room capacity of {self.room.capacity}."})
        
        if self.room.status == 'maintenance':
            raise ValidationError({"room": "Cannot book a room that is under maintenance."})
        
        # Double booking and blocked dates (critical business rule)
        from operations.services import check_allotment, free_rooms
        # ponytail: check-then-save is not locked; use select_for_update on PostgreSQL if desks collide
        if not free_rooms(self.check_in_date, self.check_out_date, self.pk).filter(pk=self.room_id).exists():
            others = ', '.join(free_rooms(self.check_in_date, self.check_out_date).values_list('room_number', flat=True)[:8])
            raise ValidationError({
                "room": "This room is already booked or blocked for the selected dates. "
                        + (f"Free rooms: {others}." if others else "No room is free; try other dates.")
            })
        check_allotment(self)
    
    def save(self, *args, **kwargs):
        if self.total_price is None and self.room and self.check_out_date > self.check_in_date:
            from operations.services import price_stay
            self.total_price = price_stay(self.room, self.check_in_date, self.check_out_date)
        self.full_clean()
        super().save(*args, **kwargs)
