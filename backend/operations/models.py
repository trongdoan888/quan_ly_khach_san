from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

SOURCE_CHOICES = [(s, s) for s in (
    'booking_com', 'expedia', 'hotels_com', 'agoda', 'walk_in', 'phone', 'email', 'website', 'agent', 'other')]
OTA_SOURCES = ['booking_com', 'expedia', 'hotels_com', 'agoda']


def choices(*values):
    return [(v, v) for v in values]


class DateRange(models.Model):
    start_date = models.DateField()
    end_date = models.DateField()

    class Meta:
        abstract = True

    def clean(self):
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValidationError({'end_date': 'End date must not be before start date.'})


class RoomBlockage(DateRange):
    room = models.ForeignKey('rooms.Room', on_delete=models.CASCADE, related_name='blockages')
    reason = models.CharField(max_length=200)


class DynamicPrice(DateRange):
    room_type = models.ForeignKey('rooms.RoomType', on_delete=models.CASCADE)
    price = models.DecimalField(max_digits=12, decimal_places=2, )


class CommissionPolicy(DateRange):
    source = models.CharField(max_length=20, choices=SOURCE_CHOICES)
    percent = models.DecimalField(max_digits=5, decimal_places=2)

    def clean(self):
        super().clean()
        if self.percent is not None and not 0 <= self.percent <= 100:
            raise ValidationError({'percent': 'Must be between 0 and 100.'})
        if self.start_date and self.end_date and CommissionPolicy.objects.exclude(pk=self.pk).filter(
                source=self.source, start_date__lte=self.end_date, end_date__gte=self.start_date).exists():
            raise ValidationError({'source': 'Another policy for this source overlaps these dates.'})


class Contract(DateRange):
    TRANSITIONS = {'draft': ['active', 'terminated'], 'active': ['expired', 'terminated']}
    partner = models.CharField(max_length=200)
    commission_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    cancellation_terms = models.TextField(blank=True)
    status = models.CharField(max_length=12, default='draft',
                              choices=choices('draft', 'active', 'expired', 'terminated'))

    def __str__(self):
        return self.partner


class Allotment(DateRange):
    contract = models.ForeignKey(Contract, on_delete=models.CASCADE, related_name='allotments')
    room_type = models.ForeignKey('rooms.RoomType', on_delete=models.PROTECT)
    committed = models.PositiveIntegerField()
    cutoff_date = models.DateField()
    released = models.BooleanField(default=False)

    def used(self, start=None, end=None):
        from reservations.models import Reservation
        return Reservation.objects.filter(
            contract=self.contract, room__room_type=self.room_type,
            booking_status__in=Reservation.ACTIVE,
            check_in_date__lte=end or self.end_date,
            check_out_date__gt=start or self.start_date).count()


class Payment(models.Model):
    reservation = models.ForeignKey('reservations.Reservation', on_delete=models.PROTECT, related_name='payments')
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    method = models.CharField(max_length=20, choices=choices('cash', 'bank_transfer', 'credit_card', 'ota_collect'))
    status = models.CharField(max_length=10, default='completed',
                              choices=choices('pending', 'completed', 'refunded', 'failed'))
    refund_status = models.CharField(max_length=10, blank=True, choices=choices('requested', 'approved', 'rejected'))
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-id']

    def clean(self):
        if self.amount is not None and self.amount <= 0:
            raise ValidationError({'amount': 'Amount must be positive.'})


class Invoice(models.Model):
    TRANSITIONS = {'draft': ['issued', 'cancelled'], 'issued': ['paid', 'cancelled']}
    reservation = models.ForeignKey('reservations.Reservation', on_delete=models.PROTECT, related_name='invoices')
    number = models.CharField(max_length=30, unique=True, editable=False)
    amount = models.DecimalField(max_digits=12, decimal_places=2, editable=False)
    vat_amount = models.DecimalField(max_digits=12, decimal_places=2, editable=False)
    is_vat_invoice = models.BooleanField(default=False)
    status = models.CharField(max_length=10, default='draft', choices=choices('draft', 'issued', 'paid', 'cancelled'))
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-id']


class OTAConfig(models.Model):
    source = models.CharField(max_length=20, unique=True, choices=[(s, s) for s in OTA_SOURCES])
    hotel_id = models.CharField(max_length=100)
    api_key = models.CharField(max_length=200, blank=True)
    webhook_secret = models.CharField(max_length=200, blank=True)
    enabled = models.BooleanField(default=True)
    sync_status = models.CharField(max_length=10, default='pending',
                                   choices=choices('pending', 'syncing', 'success', 'failed'))
    last_synced_at = models.DateTimeField(null=True, blank=True)
    # Stands in for the OTA's API until real credentials exist (see services.SimulatedOTAClient).
    simulated_feed = models.JSONField(default=list, blank=True)


class SyncLog(models.Model):
    source = models.CharField(max_length=20)
    ota_booking_id = models.CharField(max_length=100, blank=True)
    status = models.CharField(max_length=10, choices=choices('success', 'skipped', 'conflict', 'failed'))
    message = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-id']


class BookingConflict(models.Model):
    source = models.CharField(max_length=20)
    ota_booking_id = models.CharField(max_length=100)
    ota_data = models.JSONField()
    reason = models.CharField(max_length=500)
    reservation = models.ForeignKey('reservations.Reservation', on_delete=models.SET_NULL, null=True, blank=True)
    status = models.CharField(max_length=20, default='manual_review',
                              choices=choices('manual_review', 'accepted_ota', 'overridden'))
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-id']


class AuditLog(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    action = models.CharField(max_length=50)
    target = models.CharField(max_length=200)
    detail = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-id']


class Alert(models.Model):
    kind = models.CharField(max_length=20, choices=choices('new_booking', 'conflict', 'sync_failed'))
    message = models.CharField(max_length=500)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-id']
