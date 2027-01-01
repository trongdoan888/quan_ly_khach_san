"""Business rules shared by the API, the webhook and the periodic command."""
import logging
import uuid
from collections import defaultdict
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import Sum
from django.forms.models import model_to_dict
from django.utils import timezone

from customers.models import Customer
from reservations.models import Reservation
from rooms.models import Room

from .models import (Alert, Allotment, ApprovalRequest, AuditLog, BookingConflict, CommissionPolicy, Contract,
                     DailyClose, DynamicPrice, OTAConfig, Payment, ServiceCharge, SyncLog, SystemRule)

CENT = Decimal('0.01')

# key: (label, default). Values changed on the Rules screen are stored in SystemRule.
RULES = {
    'vat_rate': ('VAT rate (%)', settings.VAT_RATE),
    'discount_alert_percent': ('Alert when a discount exceeds (%)', 20),
    'cancel_free_days': ('Free cancellation up to (days before arrival)', 3),
    'cancel_fee_percent': ('Late cancellation fee (%)', 30),
    'no_show_fee_percent': ('No-show fee (%)', 100),
    'extra_adult_fee': ('Extra adult per night', 150000),
    'extra_child_fee': ('Extra child under 16 per night', 100000),
    'extra_bed_fee': ('Extra bed per night', 300000),
    'pickup4_fee': ('Airport pick-up, 4 seats', 450000),
    'dropoff4_fee': ('Airport drop-off, 4 seats', 350000),
    'pickup7_fee': ('Airport pick-up, 7 seats', 550000),
    'dropoff7_fee': ('Airport drop-off, 7 seats', 450000),
    'late_withdraw_fee': ('Penalty per room withdrawn after cut-off', 500000),
    'approval_timeout_hours': ('Escalate an approval after (hours)', 24),
}
SECRET_FIELDS = {'password', 'api_key', 'webhook_secret', 'government_id_number', 'simulated_feed'}


def rule(key):
    row = SystemRule.objects.filter(key=key).first()
    return row.value if row else Decimal(str(RULES[key][1]))


def snapshot(obj):
    return {k: str(v) for k, v in model_to_dict(obj).items() if k not in SECRET_FIELDS}


def changes(before, after):
    return '; '.join(f'{k}: {before.get(k)} -> {v}' for k, v in after.items() if before.get(k) != v)


def surcharge_of(r):
    nights_count = max((r.check_out_date - r.check_in_date).days, 0)
    per_night = (r.extra_adults * rule('extra_adult_fee') + r.extra_children * rule('extra_child_fee')
                 + r.extra_beds * rule('extra_bed_fee'))
    return per_night * nights_count + (rule(f'{r.airport_transfer}_fee') if r.airport_transfer else 0)


def cancel_fee_of(r, new_status='cancelled', today=None):
    total = r.total_price or 0
    if new_status == 'no_show':
        percent = rule('no_show_fee_percent')
    elif r.booking_status == 'checked_in' or (r.check_in_date - (today or timezone.localdate())).days < rule('cancel_free_days'):
        percent = rule('cancel_fee_percent')
    else:
        percent = 0
    return (total * percent / 100).quantize(CENT, ROUND_HALF_UP)


def amount_due(r):
    if r.booking_status in ('cancelled', 'no_show'):
        return r.cancel_fee
    extra = r.services.aggregate(s=Sum('amount'))['s'] or 0
    return (r.total_price or 0) + r.surcharge + extra


def amount_paid(r):
    return sum((p.amount - p.refunded_amount for p in r.payments.filter(status__in=['completed', 'refunded'])), Decimal(0))


def check_discount(r, user=None):
    if not (r.room and r.total_price is not None):
        return
    standard = price_stay(r.room, r.check_in_date, r.check_out_date)
    if standard and (standard - r.total_price) * 100 / standard > rule('discount_alert_percent'):
        notify('deep_discount', f'{r.pk}: price {r.total_price} against a standard {standard}')


def check_duplicate(r):
    if r.customer_id and Reservation.objects.exclude(pk=r.pk).filter(
            customer=r.customer, booking_status__in=['pending', 'confirmed', 'checked_in'],
            check_in_date__lt=r.check_out_date, check_out_date__gt=r.check_in_date).exists():
        notify('duplicate', f'{r.pk}: {r.customer.full_name} already has a booking on these dates')


def send_confirmation(r):
    if r.customer and r.customer.email and not r.customer.email.endswith('.invalid'):
        send_mail(f'[Parkside Sunline] Booking {r.pk} confirmed',
                  f'Dear {r.customer.full_name},\nYour stay from {r.check_in_date} to {r.check_out_date} is confirmed.',
                  None, [r.customer.email], fail_silently=True)


def ensure_day_open(day=None):
    day = day or timezone.localdate()
    if DailyClose.objects.filter(date=day).exists():
        raise ValidationError(f'{day} has been closed; its transactions cannot be changed.')


@transaction.atomic
def close_day(day, user=None, force=False):
    if day > timezone.localdate():
        raise ValidationError('A future day cannot be closed.')
    if DailyClose.objects.filter(date=day).exists():
        raise ValidationError('This day is already closed.')
    waiting = Payment.objects.filter(status='pending', created_at__date=day).count()
    if waiting and not force:
        raise ValidationError(f'{waiting} payment(s) are still pending. Close anyway with force.')
    figures = report(day, day)
    extra = ServiceCharge.objects.filter(created_at__date=day).aggregate(s=Sum('amount'))['s'] or 0
    extra += sum((r.surcharge for r in Reservation.objects.filter(
        check_in_date=day, booking_status__in=['confirmed', 'checked_in', 'checked_out'])), Decimal(0))
    taken = Payment.objects.filter(status__in=['completed', 'refunded'], created_at__date=day).aggregate(
        s=Sum('amount'))['s'] or 0
    close = DailyClose.objects.create(
        date=day, room_revenue=figures['revenue'], service_revenue=extra, payments=taken,
        room_nights=figures['room_nights'], occupancy=figures['occupancy'], adr=figures['adr'],
        revpar=figures['revpar'], closed_by=user)
    audit(user, 'day_close', str(day))
    return close


def approval_target(kind, target):
    # The record an approval request is about, or a ValidationError
    from .models import Allotment
    model = {'refund': Payment, 'discount': Reservation, 'cancel': Reservation, 'withdraw': Allotment}[kind]
    try:
        return model.objects.get(pk=target)
    except (model.DoesNotExist, ValueError):
        raise ValidationError({'target': f'No {model.__name__.lower()} "{target}".'})


def request_approval(kind, target, user, reason, amount=None, quantity=None):
    obj = approval_target(kind, target)
    if not reason:
        raise ValidationError({'reason': 'A reason is required.'})
    if ApprovalRequest.objects.filter(kind=kind, target=str(obj.pk), status='pending').exists():
        raise ValidationError('There is already a pending request for this.')
    if kind == 'refund':
        amount = amount or obj.amount
        if obj.status != 'completed' or obj.refund_status in ('requested', 'approved', 'done'):
            raise ValidationError('This payment cannot be refunded.')
        if not 0 < amount <= obj.amount:
            raise ValidationError({'amount': 'Must be positive and no more than the payment.'})
        obj.refund_status, obj.refund_amount, obj.refund_reason = 'requested', amount, reason
        obj.save()
    elif kind == 'discount':
        if amount is None or amount < 0 or obj.booking_status not in ('pending', 'confirmed', 'checked_in'):
            raise ValidationError({'amount': 'Give the new price of an open booking.'})
    elif kind == 'cancel':
        if 'cancelled' not in Reservation.TRANSITIONS.get(obj.booking_status, []):
            raise ValidationError('This booking cannot be cancelled.')
    else:
        if not quantity or obj.released or quantity > obj.committed - obj.used():
            raise ValidationError({'quantity': 'Withdraw at least one unused room of this allotment.'})
    item = ApprovalRequest.objects.create(kind=kind, target=str(obj.pk), amount=amount, quantity=quantity,
                                          reason=reason, requested_by=user)
    audit(user, 'approval_request', f'{kind} {obj.pk}', reason)
    notify('approval', f'{kind} request for {obj.pk}: {reason}')
    return item


@transaction.atomic
def decide(item, approve, user, note=''):
    if item.status != 'pending':
        raise ValidationError('This request has already been decided.')
    if item.requested_by_id == user.pk and user.role != 'admin':
        raise ValidationError('Someone else has to decide your own request.')
    obj = approval_target(item.kind, item.target)
    if item.kind == 'refund':
        obj.refund_status = 'approved' if approve else 'rejected'
        obj.save()
    elif approve and item.kind == 'discount':
        obj.total_price = item.amount
        obj.commission_amount = commission(obj.source, item.amount, obj.check_in_date, obj.contract)
        obj.save()
        check_discount(obj)
    elif approve and item.kind == 'cancel':
        obj.cancel_fee = cancel_fee_of(obj)
        obj.booking_status, obj.cancel_reason = 'cancelled', item.reason
        obj.save()
        apply_status(obj, 'cancelled')
    elif approve and item.kind == 'withdraw':
        if item.quantity > obj.committed - obj.used():
            raise ValidationError('Those rooms have been booked in the meantime.')
        obj.committed -= item.quantity
        obj.save(update_fields=['committed'])
        if timezone.localdate() > obj.cutoff_date:
            notify('late_withdraw', f'Allotment {obj.pk}: late withdrawal, penalty '
                                    f'{item.quantity * rule("late_withdraw_fee")}')
    item.status = 'approved' if approve else 'rejected'
    item.decided_by, item.decision_note = user, note[:300]
    item.save()
    audit(user, 'approval_' + item.status, f'{item.kind} {item.target}', note)
    requester = item.requested_by
    if requester and requester.email:
        send_mail(f'[Hotel] Request {item.status}', f'{item.kind} {item.target}: {item.status}. {note}',
                  None, [requester.email], fail_silently=True)
    return item


def escalate_approvals():
    limit = timezone.now() - timedelta(hours=int(rule('approval_timeout_hours')))
    for item in ApprovalRequest.objects.filter(status='pending', escalated=False, created_at__lt=limit):
        notify('approval', f'Overdue: {item.kind} request for {item.target} is waiting for the hotel owner')
        item.escalated = True
        item.save(update_fields=['escalated'])


def audit(user, action, target, detail=''):
    # A failing audit trail must not block the business transaction (UC24)
    try:
        with transaction.atomic():
            AuditLog.objects.create(user=user if user and user.is_authenticated else None,
                                    action=action, target=str(target)[:200], detail=str(detail)[:2000])
    except Exception as exc:
        logging.getLogger(__name__).error('Audit write failed: %s', exc)
        send_mail('[Hotel] Audit log failure', str(exc), None, list(get_user_model().objects.filter(
            role='admin').exclude(email='').values_list('email', flat=True)), fail_silently=True)


def notify(kind, message):
    Alert.objects.create(kind=kind, message=message[:500])
    emails = [e for e in get_user_model().objects.filter(role__in=['fom', 'admin', 'owner'], is_active=True)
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
        return (total * Decimal(contract.commission_percent) / 100).quantize(CENT, ROUND_HALF_UP)
    policy = best_policy(total, on, source=source, staff__isnull=True)
    return policy_value(policy, total)


def best_policy(total, on, **target):
    """The highest tier the amount reaches."""
    return CommissionPolicy.objects.filter(
        start_date__lte=on, end_date__gte=on, min_amount__lte=total, **target).order_by('-min_amount').first()


def policy_value(policy, total):
    if not policy:
        return Decimal('0.00')
    return (total * policy.percent / 100 + policy.bonus).quantize(CENT, ROUND_HALF_UP)


def staff_performance(start, end):
    rows = {}
    for r in Reservation.objects.filter(created_by__isnull=False, check_in_date__gte=start,
                                        check_in_date__lte=end).select_related('created_by'):
        row = rows.setdefault(r.created_by_id, {
            'staff': r.created_by.username, 'role': r.created_by.role, 'bookings': 0, 'cancelled': 0,
            'revenue': Decimal(0), 'commission': Decimal(0)})
        row['bookings'] += 1
        if r.booking_status in ('cancelled', 'no_show'):
            row['cancelled'] += 1
        elif r.booking_status != 'pending':
            total = r.total_price or Decimal(0)
            row['revenue'] += total
            row['commission'] += policy_value(best_policy(total, r.check_in_date, staff=r.created_by_id), total)
    return sorted(rows.values(), key=lambda row: -row['revenue'])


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
        room.status = 'dirty'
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
    if config.source == 'beds24' and config.api_key:
        from .beds24 import Beds24Client
        return Beds24Client(config)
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
            'price': Decimal(str(data['price'])) if data.get('price') else None,
        }
    except (KeyError, TypeError, ValueError, ArithmeticError) as exc:
        raise ValidationError(f'Invalid OTA data: {exc!r}')
    if parsed['check_out_date'] <= parsed['check_in_date']:
        raise ValidationError('Invalid OTA data: check-out must be after check-in.')
    return parsed


def _pick_room(p, current=None):
    rooms = free_rooms(p['check_in_date'], p['check_out_date'], current and current.pk).filter(
        room_type__name__iexact=p['room_type'], capacity__gte=p['number_of_guests'])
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
    # the channel's selling price when it sends one
    reservation.total_price = p['price'] or price_stay(room, p['check_in_date'], p['check_out_date'])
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
        if same and current.room and current.room.room_type.name.lower() == p['room_type'].lower():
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
    return (amount * rule('vat_rate') / 100).quantize(CENT, ROUND_HALF_UP)
