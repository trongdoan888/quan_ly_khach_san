"""Business rules shared by the API, the webhook and the periodic command."""
import uuid
from collections import defaultdict
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone

from customers.models import Customer
from reservations.models import Reservation
from rooms.models import Room

from .models import (Alert, Allotment, AuditLog, BookingConflict, CommissionPolicy, Contract, DynamicPrice,
                     OTAConfig, SyncLog)

CENT = Decimal('0.01')


def audit(user, action, target, detail=''):
    AuditLog.objects.create(user=user if user and user.is_authenticated else None,
                            action=action, target=str(target)[:200], detail=str(detail)[:2000])


def notify(kind, message):
    Alert.objects.create(kind=kind, message=message[:500])
    emails = [e for e in get_user_model().objects.filter(role__in=['fom', 'admin'], is_active=True)
              .values_list('email', flat=True) if e]
    if emails:
        send_mail(f'[Hotel] {kind}', message, None, emails, fail_silently=True)


def nights(start, end):
    return [start + timedelta(days=i) for i in range((end - start).days)]


def price_stay(room, check_in, check_out):
    prices = list(DynamicPrice.objects.filter(
        room_type=room.room_type, start_date__lt=check_out, end_date__gte=check_in).order_by('id'))
    total = Decimal(0)
    for night in nights(check_in, check_out):
        match = [p.price for p in prices if p.start_date <= night <= p.end_date]
        total += Decimal(str(match[-1] if match else room.price_per_night))
    return total


def commission(source, total, on, contract=None):
    if contract:
        percent = contract.commission_percent
    else:
        policy = CommissionPolicy.objects.filter(source=source, start_date__lte=on, end_date__gte=on).first()
        percent = policy.percent if policy else 0
    return (total * Decimal(percent) / 100).quantize(CENT, ROUND_HALF_UP)


def free_rooms(check_in, check_out, exclude_reservation=None):
    """Rooms with no active booking, blockage or maintenance in [check_in, check_out)."""
    busy = Reservation.objects.filter(
        booking_status__in=['pending', 'confirmed', 'checked_in'], room__isnull=False,
        check_in_date__lt=check_out, check_out_date__gt=check_in)
    if exclude_reservation:
        busy = busy.exclude(pk=exclude_reservation)
    return (Room.objects.exclude(status='maintenance')
            .exclude(id__in=busy.values('room_id'))
            .exclude(blockages__start_date__lt=check_out, blockages__end_date__gte=check_in))


def check_allotment(reservation):
    """Keep committed rooms for partners: contract bookings draw from them, others cannot eat into them."""
    room_type = reservation.room.room_type
    open_allotments = Allotment.objects.filter(
        room_type=room_type, released=False, contract__status='active',
        cutoff_date__gte=timezone.localdate(),
        start_date__lt=reservation.check_out_date, end_date__gte=reservation.check_in_date)
    free = free_rooms(reservation.check_in_date, reservation.check_out_date, reservation.pk).filter(
        room_type=room_type).count()
    if reservation.contract:
        own = [a for a in Allotment.objects.filter(
            contract=reservation.contract, room_type=room_type, released=False,
            start_date__lte=reservation.check_in_date,
            end_date__gte=reservation.check_out_date - timedelta(days=1))]
        if reservation.contract.status != 'active' or not own:
            raise ValidationError({'contract': 'No active allotment covers these dates and room type.'})
        already = Reservation.objects.filter(pk=reservation.pk, contract=reservation.contract).exists()
        if not already and own[0].used() >= own[0].committed:
            raise ValidationError({'contract': 'The allotment is fully used.'})
        open_allotments = open_allotments.exclude(contract=reservation.contract)
    held = sum(max(a.committed - a.used(reservation.check_in_date, reservation.check_out_date), 0)
               for a in open_allotments)
    if free - 1 < held:
        raise ValidationError({'room': 'Remaining rooms of this type are committed to partner allotments.'})


def apply_status(reservation, new_status):
    """Keep Room.status in step with check-in / check-out."""
    room = reservation.room
    if room and new_status == 'checked_in':
        room.status = 'occupied'
        room.save()
    elif room and new_status in ('checked_out', 'cancelled') and room.status == 'occupied':
        room.status = 'available'
        room.save()


def release_expired_allotments(today=None):
    today = today or timezone.localdate()
    Contract.objects.filter(status='active', end_date__lt=today).update(status='expired')
    count = 0
    for a in Allotment.objects.filter(released=False, cutoff_date__lt=today):
        pending = Reservation.objects.filter(
            contract=a.contract, room__room_type=a.room_type, booking_status='pending',
            check_in_date__lte=a.end_date, check_out_date__gt=a.start_date)
        cancelled = pending.update(booking_status='cancelled')
        a.released = True
        a.save(update_fields=['released'])
        audit(None, 'allotment_release', f'Allotment {a.pk} {a.contract}', f'{cancelled} pending bookings cancelled')
        count += 1
    return count


class SimulatedOTAClient:
    """ponytail: no real OTA credentials; replace fetch_bookings() with each OTA's HTTP API."""

    def __init__(self, config):
        self.config = config

    def fetch_bookings(self):
        return self.config.simulated_feed


def get_ota_client(config):
    return SimulatedOTAClient(config)


def _parse(data):
    try:
        parsed = {
            'ota_booking_id': str(data['ota_booking_id']),
            'check_in_date': date.fromisoformat(data['check_in_date']),
            'check_out_date': date.fromisoformat(data['check_out_date']),
            'number_of_guests': int(data.get('number_of_guests', 1)),
            'room_type': data['room_type'],
            'guest_name': data['guest_name'],
            'guest_email': data['guest_email'],
            'guest_phone': data.get('guest_phone', ''),
            'cancelled': bool(data.get('cancelled')),
        }
    except (KeyError, TypeError, ValueError) as exc:
        raise ValidationError(f'Invalid OTA data: {exc!r}')
    if parsed['check_out_date'] <= parsed['check_in_date']:
        raise ValidationError('Invalid OTA data: check-out must be after check-in.')
    return parsed


def _pick_room(p, current=None):
    rooms = free_rooms(p['check_in_date'], p['check_out_date'], current and current.pk).filter(
        room_type__name=p['room_type'], capacity__gte=p['number_of_guests'])
    if current and current.room and rooms.filter(pk=current.room_id).exists():
        return current.room
    return rooms.first()


def _write_ota_booking(source, p, current):
    room = _pick_room(p, current)
    if not room:
        raise ValidationError(f"No free {p['room_type']} room for {p['check_in_date']} - {p['check_out_date']}.")
    if current:
        reservation = current
    else:
        customer, _ = Customer.objects.get_or_create(email=p['guest_email'], defaults={
            'full_name': p['guest_name'], 'phone': p['guest_phone'], 'address': '-',
            'government_id_number': f"OTA-{uuid.uuid4().hex[:12]}"})
        reservation = Reservation(
            reservation_number=f'RES-{uuid.uuid4().hex[:12].upper()}', customer=customer, source=source,
            ota_booking_id=p['ota_booking_id'], booking_status='confirmed')
    reservation.room = room
    for field in ('check_in_date', 'check_out_date', 'number_of_guests'):
        setattr(reservation, field, p[field])
    reservation.total_price = price_stay(room, p['check_in_date'], p['check_out_date'])
    reservation.commission_amount = commission(source, reservation.total_price, p['check_in_date'])
    reservation.save()
    return reservation


def _latest_from_ota(source, booking_id, data):
    """Ask the OTA again before bothering a human; keep what we have if it cannot answer."""
    config = OTAConfig.objects.filter(source=source, enabled=True).first()
    if not config:
        return data
    try:
        return next((item for item in get_ota_client(config).fetch_bookings()
                     if str(item.get('ota_booking_id')) == booking_id), data)
    except Exception as exc:
        SyncLog.objects.create(source=source, ota_booking_id=booking_id, status='failed', message=str(exc)[:500])
        return data


@transaction.atomic
def sync_booking_from_ota(source, data, refreshed=False):
    """Create/update a booking from OTA data. Anything we cannot apply goes to manual review."""
    def log(status, message='', booking_id=''):
        SyncLog.objects.create(source=source, ota_booking_id=booking_id, status=status, message=message[:500])
        return status

    try:
        p = _parse(data)
    except ValidationError as exc:
        notify('sync_failed', f'{source}: {exc.messages[0]}')
        return log('failed', exc.messages[0])
    booking_id = p['ota_booking_id']
    current = Reservation.objects.filter(source=source, ota_booking_id=booking_id).first()

    if p['cancelled']:
        if current and current.booking_status in ('pending', 'confirmed'):
            current.booking_status = 'cancelled'
            current.save()
            audit(None, 'ota_cancel', current.pk)
            return log('success', 'cancelled', booking_id)
        if not current or current.booking_status == 'cancelled':
            return log('skipped', 'nothing to cancel', booking_id)
    elif current:
        same = all(getattr(current, f) == p[f] for f in ('check_in_date', 'check_out_date', 'number_of_guests'))
        if same and current.room and current.room.room_type.name == p['room_type']:
            return log('skipped', 'unchanged', booking_id)

    try:
        if p['cancelled'] or (current and current.booking_status not in ('pending', 'confirmed')):
            raise ValidationError(f'OTA changed a booking that is already {current.booking_status}.')
        with transaction.atomic():
            reservation = _write_ota_booking(source, p, current)
    except ValidationError as exc:
        latest = data if refreshed else _latest_from_ota(source, booking_id, data)
        if latest != data:
            return sync_booking_from_ota(source, latest, refreshed=True)
        reason = '; '.join(exc.messages)
        if not BookingConflict.objects.filter(source=source, ota_booking_id=booking_id,
                                              status='manual_review', ota_data=data).exists():
            BookingConflict.objects.create(source=source, ota_booking_id=booking_id, ota_data=data,
                                           reason=reason[:500], reservation=current)
            notify('conflict', f'{source} {booking_id}: {reason}')
        return log('conflict', reason, booking_id)

    audit(None, 'ota_update' if current else 'ota_create', reservation.pk, source)
    if not current:
        notify('new_booking', f'New booking {reservation.pk} from {source}')
    return log('success', '', booking_id)


@transaction.atomic
def resolve_conflict(conflict, accept_ota, user):
    if conflict.status != 'manual_review':
        raise ValidationError('This conflict is already resolved.')
    if accept_ota:
        p = _parse(conflict.ota_data)
        current = Reservation.objects.filter(source=conflict.source, ota_booking_id=p['ota_booking_id']).first()
        if p['cancelled'] and current:
            current.booking_status = 'cancelled'
            current.save()
            apply_status(current, 'cancelled')
        elif not p['cancelled']:
            current = _write_ota_booking(conflict.source, p, current)
        conflict.reservation = current
    conflict.status = 'accepted_ota' if accept_ota else 'overridden'
    conflict.save()
    audit(user, 'conflict_' + conflict.status, f'Conflict {conflict.pk}')


def pull_all():
    for config in OTAConfig.objects.filter(enabled=True):
        config.sync_status = 'syncing'
        config.save(update_fields=['sync_status'])
        try:
            results = [sync_booking_from_ota(config.source, item)
                       for item in get_ota_client(config).fetch_bookings()]
            config.sync_status = 'failed' if 'failed' in results else 'success'
        except Exception as exc:  # one broken OTA must not stop the others
            config.sync_status = 'failed'
            SyncLog.objects.create(source=config.source, status='failed', message=str(exc)[:500])
            notify('sync_failed', f'{config.source}: {exc}')
        config.last_synced_at = timezone.now()
        config.save(update_fields=['sync_status', 'last_synced_at'])


def report(start, end, group='day'):
    """Revenue is spread evenly over each night of the stay."""
    rooms = Room.objects.count()
    days = (end - start).days + 1
    periods, sources = defaultdict(Decimal), defaultdict(Decimal)
    total, sold = Decimal(0), 0
    stays = Reservation.objects.filter(
        booking_status__in=['confirmed', 'checked_in', 'checked_out'],
        check_in_date__lte=end, check_out_date__gt=start)
    for r in stays:
        stay = nights(r.check_in_date, r.check_out_date)
        per_night = (r.total_price or 0) / len(stay)
        for night in stay:
            if not start <= night <= end:
                continue
            key = {'day': night.isoformat(), 'week': '%d-W%02d' % night.isocalendar()[:2],
                   'month': night.strftime('%Y-%m')}[group]
            periods[key] += per_night
            sources[r.source] += per_night
            total += per_night
            sold += 1
    money = lambda v: float(Decimal(v).quantize(CENT, ROUND_HALF_UP))
    return {
        'revenue': money(total),
        'room_nights': sold,
        'adr': money(total / sold) if sold else 0,
        'revpar': money(total / (rooms * days)) if rooms else 0,
        'occupancy': round(sold / (rooms * days) * 100, 2) if rooms else 0,
        'by_period': [{'period': k, 'revenue': money(v)} for k, v in sorted(periods.items())],
        'by_source': [{'source': k, 'revenue': money(v)} for k, v in sorted(sources.items())],
    }


def vat_of(amount):
    return (amount * Decimal(str(settings.VAT_RATE)) / 100).quantize(CENT, ROUND_HALF_UP)
