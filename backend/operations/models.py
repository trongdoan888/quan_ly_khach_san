from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

SOURCE_CHOICES = [(s, s) for s in (
    'booking_com', 'expedia', 'hotels_com', 'agoda', 'beds24', 'walk_in', 'phone', 'email', 'website', 'agent', 'other')]
OTA_SOURCES = ['booking_com', 'expedia', 'hotels_com', 'agoda', 'beds24']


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
    source = models.CharField(max_length=20, choices=SOURCE_CHOICES, blank=True)
    percent = models.DecimalField(max_digits=5, decimal_places=2)
    # A policy is either for a sales channel (source) or for a member of staff
    staff = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, blank=True)
    min_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    bonus = models.DecimalField(max_digits=12, decimal_places=2, default=0)

    def clean(self):
        super().clean()
        if self.percent is not None and not 0 <= self.percent <= 100:
            raise ValidationError({'percent': 'Must be between 0 and 100.'})
        if bool(self.source) == bool(self.staff_id):
            raise ValidationError({'source': 'Choose either a source or a staff member.'})
        if self.min_amount < 0 or self.bonus < 0:
            raise ValidationError({'bonus': 'Amounts cannot be negative.'})
        if self.start_date and self.end_date and CommissionPolicy.objects.exclude(pk=self.pk).filter(
                source=self.source, staff=self.staff_id, min_amount=self.min_amount,
                start_date__lte=self.end_date, end_date__gte=self.start_date).exists():
            raise ValidationError({'source': 'Another policy with the same target overlaps these dates.'})


class Contract(DateRange):
    TRANSITIONS = {'draft': ['active', 'terminated'], 'active': ['expired', 'terminated']}
    partner = models.CharField(max_length=200)
    commission_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    cancellation_terms = models.TextField(blank=True)
    payment_terms = models.TextField(blank=True)
    legal_info = models.TextField(blank=True)
    document = models.FileField(upload_to='contracts/', blank=True)
    quotation = models.ForeignKey('Quotation', on_delete=models.SET_NULL, null=True, blank=True)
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

    def clean(self):
        super().clean()
        if not (self.start_date and self.end_date and self.room_type_id and self.committed is not None):
            return
        if self.contract_id and self.contract.status != 'active':
            raise ValidationError({'contract': 'Activate the contract before allocating rooms.'})
        from rooms.models import Room
        capacity = Room.objects.filter(room_type_id=self.room_type_id).exclude(status='maintenance').count()
        others = list(Allotment.objects.exclude(pk=self.pk).filter(
            room_type_id=self.room_type_id, released=False,
            start_date__lte=self.end_date, end_date__gte=self.start_date))
        day = self.start_date
        while day <= self.end_date:
            held = self.committed + sum(a.committed for a in others if a.start_date <= day <= a.end_date)
            if held > capacity:
                raise ValidationError({'committed': f'Only {capacity} rooms of this type; {held} would be committed on {day}.'})
            day += timedelta(days=1)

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
    refund_status = models.CharField(max_length=10, blank=True,
                                     choices=choices('requested', 'approved', 'rejected', 'done'))
    refund_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    refund_reason = models.CharField(max_length=300, blank=True)
    refunded_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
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
    buyer_name = models.CharField(max_length=200, blank=True)
    company_name = models.CharField(max_length=200, blank=True)
    tax_code = models.CharField(max_length=20, blank=True)
    address = models.CharField(max_length=300, blank=True)
    email = models.EmailField(blank=True)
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

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValidationError('Audit entries cannot be changed.')
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError('Audit entries cannot be deleted.')


class Alert(models.Model):
    kind = models.CharField(max_length=20, choices=choices(
        'new_booking', 'conflict', 'sync_failed', 'deep_discount', 'duplicate', 'approval', 'late_withdraw'))
    message = models.CharField(max_length=500)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-id']


class SystemRule(models.Model):
    """Values that override services.RULES."""
    key = models.CharField(max_length=40, primary_key=True)
    value = models.DecimalField(max_digits=12, decimal_places=2)


class Quotation(models.Model):
    TRANSITIONS = {'new': ['sent', 'rejected'], 'sent': ['accepted', 'rejected']}
    partner = models.CharField(max_length=200)
    contact_email = models.EmailField(blank=True)
    room_type = models.ForeignKey('rooms.RoomType', on_delete=models.PROTECT)
    rooms = models.PositiveIntegerField()
    check_in_date = models.DateField()
    check_out_date = models.DateField()
    nightly_price = models.DecimalField(max_digits=12, decimal_places=2)
    terms = models.TextField(blank=True)
    valid_until = models.DateField()
    status = models.CharField(max_length=10, default='new', choices=choices('new', 'sent', 'accepted', 'rejected'))
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-id']

    def clean(self):
        if self.check_in_date and self.check_out_date and self.check_out_date <= self.check_in_date:
            raise ValidationError({'check_out_date': 'Check-out date must be after check-in date.'})
        if self.rooms == 0 or (self.nightly_price is not None and self.nightly_price <= 0):
            raise ValidationError({'nightly_price': 'Rooms and price must be positive.'})


class ServiceCharge(models.Model):
    """Laundry, restaurant, damage... added to a stay."""
    reservation = models.ForeignKey('reservations.Reservation', on_delete=models.PROTECT, related_name='services')
    description = models.CharField(max_length=200)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-id']

    def clean(self):
        if self.amount is not None and self.amount <= 0:
            raise ValidationError({'amount': 'Amount must be positive.'})


class ApprovalRequest(models.Model):
    kind = models.CharField(max_length=20, choices=choices('refund', 'discount', 'cancel', 'withdraw'))
    target = models.CharField(max_length=40)
    amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    quantity = models.PositiveIntegerField(null=True, blank=True)
    reason = models.CharField(max_length=300)
    status = models.CharField(max_length=10, default='pending', choices=choices('pending', 'approved', 'rejected'))
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='+')
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name='+')
    decision_note = models.CharField(max_length=300, blank=True)
    escalated = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-id']


class DailyClose(models.Model):
    date = models.DateField(unique=True)
    room_revenue = models.DecimalField(max_digits=14, decimal_places=2)
    service_revenue = models.DecimalField(max_digits=14, decimal_places=2)
    payments = models.DecimalField(max_digits=14, decimal_places=2)
    room_nights = models.PositiveIntegerField()
    occupancy = models.DecimalField(max_digits=6, decimal_places=2)
    adr = models.DecimalField(max_digits=14, decimal_places=2)
    revpar = models.DecimalField(max_digits=14, decimal_places=2)
    closed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-date']
