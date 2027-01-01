import csv
import hashlib
import hmac
import json
import uuid
from datetime import date, timedelta
from decimal import Decimal
from xml.etree import ElementTree

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.mail import send_mail
from django.db.models import ProtectedError
from django.http import FileResponse, HttpResponse
from django.utils import timezone
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action, api_view, authentication_classes, permission_classes
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import exception_handler

from authentication.models import RolePermission
from authentication.passwords import send_set_password_link
from authentication.permissions import APPROVERS, DEFAULTS, ROLES, allowed, can, only, permissions_for
from reservations.models import Reservation
from rooms.models import Room

from . import models, services


def api_exception_handler(exc, context):
    """Model validation errors become 400s; refused requests are audited."""
    if isinstance(exc, DjangoValidationError):
        exc = ValidationError(exc.message_dict if hasattr(exc, 'error_dict') else exc.messages)
    if isinstance(exc, ProtectedError):
        exc = ValidationError('This record is used elsewhere and cannot be deleted.')
    response = exception_handler(exc, context)
    if response is not None and response.status_code == 403:
        request = context['request']
        services.audit(request.user, 'denied', f'{request.method} {request.path}')
    return response


class CheckedSerializer(serializers.ModelSerializer):
    """Runs the model's clean() so rules live in one place."""

    def validate(self, attrs):
        model = self.Meta.model
        obj = model.objects.get(pk=self.instance.pk) if self.instance else model()
        for key, value in attrs.items():
            setattr(obj, key, value)
        obj.clean()
        return attrs


def serializer_for(model_class, read_only=(), **extra):
    meta = type('Meta', (), {'model': model_class, 'fields': '__all__',
                             'read_only_fields': list(read_only), 'extra_kwargs': extra})
    return type(model_class.__name__ + 'Serializer', (CheckedSerializer,), {'Meta': meta})


class Audited:
    def perform_create(self, serializer):
        obj = serializer.save()
        services.audit(self.request.user, 'create', f'{type(obj).__name__} {obj.pk}')

    def perform_update(self, serializer):
        before = services.snapshot(serializer.instance)
        obj = serializer.save()
        services.audit(self.request.user, 'update', f'{type(obj).__name__} {obj.pk}',
                       services.changes(before, services.snapshot(obj)))

    def perform_destroy(self, obj):
        target = f'{type(obj).__name__} {obj.pk}'
        obj.delete()
        services.audit(self.request.user, 'delete', target)


class Crud(Audited, viewsets.ModelViewSet):
    pagination_class = None

    def transition(self, new_status):
        obj = self.get_object()
        if new_status not in obj.TRANSITIONS.get(obj.status, []):
            raise ValidationError(f'Cannot change {obj.status} to {new_status}.')
        obj.status = new_status
        obj.save(update_fields=['status'])
        services.audit(self.request.user, new_status, f'{type(obj).__name__} {obj.pk}')
        return Response(self.get_serializer(obj).data)


class BlockageViewSet(Crud):
    queryset = models.RoomBlockage.objects.order_by('-start_date')
    serializer_class = serializer_for(models.RoomBlockage)
    permission_classes = [can('blockages')]


class DynamicPriceViewSet(Crud):
    queryset = models.DynamicPrice.objects.order_by('-start_date')
    serializer_class = serializer_for(models.DynamicPrice)
    permission_classes = [can('pricing')]


class PolicyViewSet(Crud):
    queryset = models.CommissionPolicy.objects.order_by('source', '-start_date')
    serializer_class = serializer_for(models.CommissionPolicy)
    permission_classes = [can('commissions')]


class ContractSerializer(serializer_for(models.Contract, read_only=['status', 'quotation'])):
    document = serializers.SerializerMethodField()

    def get_document(self, obj):
        return obj.document.name.rsplit('/', 1)[-1] if obj.document else ''


class ContractViewSet(Crud):
    queryset = models.Contract.objects.order_by('-id')
    serializer_class = ContractSerializer
    permission_classes = [can('contracts')]

    @action(detail=True, methods=['post'])
    def activate(self, request, pk=None):
        if not self.get_object().document:
            raise ValidationError('Upload the signed legal documents before activating the contract.')
        return self.transition('active')

    @action(detail=True, methods=['post'])
    def terminate(self, request, pk=None):
        return self.transition('terminated')

    @action(detail=True, methods=['post'], parser_classes=[MultiPartParser])
    def attach(self, request, pk=None):
        contract, upload = self.get_object(), request.FILES.get('file')
        if not upload or upload.size > 5 * 1024 * 1024 or \
                not upload.name.lower().endswith(('.pdf', '.docx', '.jpg', '.jpeg', '.png')):
            raise ValidationError('Attach a PDF, Word or image file of at most 5 MB.')
        contract.document = upload
        contract.save(update_fields=['document'])
        services.audit(request.user, 'attach', f'Contract {contract.pk}', upload.name)
        return Response(self.get_serializer(contract).data)

    @action(detail=True)
    def document(self, request, pk=None):
        contract = self.get_object()
        if not contract.document:
            raise NotFound('No document attached.')
        return FileResponse(contract.document.open('rb'), as_attachment=True,
                            filename=contract.document.name.rsplit('/', 1)[-1])


class QuotationSerializer(serializer_for(models.Quotation, read_only=['status'])):
    code = serializers.SerializerMethodField()
    room_type_name = serializers.CharField(source='room_type.name', read_only=True)
    total = serializers.SerializerMethodField()
    expired = serializers.SerializerMethodField()

    def get_code(self, obj):
        return f'QT-{obj.pk:05d}'

    def get_total(self, obj):
        return str(obj.nightly_price * obj.rooms * (obj.check_out_date - obj.check_in_date).days)

    def get_expired(self, obj):
        return obj.valid_until < timezone.localdate() and obj.status in ('new', 'sent')


class QuotationViewSet(Crud):
    queryset = models.Quotation.objects.select_related('room_type')
    serializer_class = QuotationSerializer
    permission_classes = [can('quotes')]

    def _open(self):
        quote = self.get_object()
        if quote.valid_until < timezone.localdate():
            raise ValidationError('This quotation has expired.')
        return quote

    @action(detail=True, methods=['post'])
    def send(self, request, pk=None):
        quote = self._open()
        response = self.transition('sent')
        if quote.contact_email:
            send_mail(f'[Parkside Sunline] Quotation QT-{quote.pk:05d}',
                      f'{quote.partner}: {quote.rooms} x {quote.room_type.name}, {quote.check_in_date} - '
                      f'{quote.check_out_date}, {quote.nightly_price} per room-night. Valid until '
                      f'{quote.valid_until}.\n{quote.terms}', None, [quote.contact_email], fail_silently=True)
        return response

    @action(detail=True, methods=['post'])
    def accept(self, request, pk=None):
        self._open()
        return self.transition('accepted')

    @action(detail=True, methods=['post'])
    def reject(self, request, pk=None):
        return self.transition('rejected')

    @action(detail=True, methods=['post'])
    def create_contract(self, request, pk=None):
        quote = self.get_object()
        if not allowed(request.user, 'contracts', write=True):
            raise PermissionDenied('You may not create contracts.')
        if quote.status != 'accepted' or models.Contract.objects.filter(quotation=quote).exists():
            raise ValidationError('Only an accepted quotation without a contract can become one.')
        contract = models.Contract.objects.create(
            partner=quote.partner, start_date=quote.check_in_date, end_date=quote.check_out_date,
            payment_terms=quote.terms, quotation=quote)
        services.audit(request.user, 'create', f'Contract {contract.pk}', f'from quotation {quote.pk}')
        return Response({'contract': contract.pk})


class AllotmentSerializer(serializer_for(models.Allotment, read_only=['released'])):
    used = serializers.SerializerMethodField()
    remaining = serializers.SerializerMethodField()

    def get_used(self, obj):
        return obj.used()

    def get_remaining(self, obj):
        return 0 if obj.released else max(obj.committed - obj.used(), 0)


class AllotmentViewSet(Crud):
    queryset = models.Allotment.objects.order_by('-start_date')
    serializer_class = AllotmentSerializer
    permission_classes = [can('contracts')]


class PaymentSerializer(serializer_for(models.Payment, read_only=['refund_status', 'refund_amount',
                                                                  'refund_reason', 'refunded_amount'])):
    allow_overpay = serializers.BooleanField(write_only=True, required=False)

    def validate(self, attrs):
        overpay = attrs.pop('allow_overpay', False)
        attrs = super().validate(attrs)
        reservation = attrs['reservation']
        balance = services.amount_due(reservation) - services.amount_paid(reservation)
        if attrs['amount'] > balance and not overpay:
            raise ValidationError({'amount': f'Exceeds the balance of {balance}. Tick "allow overpayment" to keep it.'})
        return attrs


class PaymentViewSet(Audited, mixins.CreateModelMixin, viewsets.ReadOnlyModelViewSet):
    queryset = models.Payment.objects.all()
    serializer_class = PaymentSerializer
    pagination_class = None
    filterset_fields = ['reservation', 'refund_status']

    def get_permissions(self):
        if self.action in ('approve_refund', 'reject_refund'):
            return [only(*APPROVERS)()]
        if self.action == 'refund':
            return [only('accountant')()]
        return [can('payments')()]

    def perform_create(self, serializer):
        if serializer.validated_data.get('status') == 'refunded':
            raise ValidationError('Refunds need a request and FOM approval.')
        services.ensure_day_open()
        super().perform_create(serializer)

    def _done(self, payment):
        payment.refresh_from_db()
        return Response(self.get_serializer(payment).data)

    @action(detail=True, methods=['post'])
    def request_refund(self, request, pk=None):
        payment = self.get_object()
        amount = request.data.get('amount')
        try:
            amount = Decimal(str(amount)) if amount else None
        except ArithmeticError:
            raise ValidationError({'amount': 'Not a number.'})
        services.request_approval('refund', payment.pk, request.user, str(request.data.get('reason', ''))[:300], amount)
        return self._done(payment)

    def _decide(self, approve):
        payment = self.get_object()
        item = models.ApprovalRequest.objects.filter(kind='refund', target=str(payment.pk), status='pending').first()
        if not item:
            raise ValidationError('There is no pending refund request.')
        services.decide(item, approve, self.request.user, str(self.request.data.get('note', '')))
        return self._done(payment)

    @action(detail=True, methods=['post'])
    def approve_refund(self, request, pk=None):
        return self._decide(True)

    @action(detail=True, methods=['post'])
    def reject_refund(self, request, pk=None):
        return self._decide(False)

    @action(detail=True, methods=['post'])
    def refund(self, request, pk=None):
        """The accountant pays out an approved refund."""
        payment = self.get_object()
        if payment.refund_status != 'approved':
            raise ValidationError('The refund has not been approved.')
        services.ensure_day_open()
        payment.refunded_amount, payment.refund_status = payment.refund_amount, 'done'
        if payment.refunded_amount == payment.amount:
            payment.status = 'refunded'
        payment.save()
        services.audit(request.user, 'refund', f'Payment {payment.pk}', payment.refunded_amount)
        return self._done(payment)


def _check_buyer(data):
    if data.get('is_vat_invoice') and not all(data.get(f) for f in ('company_name', 'tax_code', 'address')):
        raise ValidationError({'tax_code': 'A VAT invoice needs the company name, tax code and address.'})


BUYER = ['is_vat_invoice', 'buyer_name', 'company_name', 'tax_code', 'address', 'email']


class InvoiceViewSet(Crud):
    queryset = models.Invoice.objects.all()
    serializer_class = serializer_for(models.Invoice, read_only=['status'])
    permission_classes = [can('invoices')]

    def perform_create(self, serializer):
        reservation = serializer.validated_data['reservation']
        amount = services.amount_due(reservation)
        if not amount:
            raise ValidationError('This booking has nothing to invoice.')
        if reservation.invoices.exclude(status='cancelled').exists():
            raise ValidationError('This booking already has an invoice.')
        _check_buyer(serializer.validated_data)
        invoice = serializer.save(
            number=f'INV-{timezone.localdate():%Y%m}-{uuid.uuid4().hex[:8].upper()}',
            amount=amount, vat_amount=services.vat_of(amount),
            buyer_name=serializer.validated_data.get('buyer_name') or reservation.customer.full_name)
        services.audit(self.request.user, 'create', f'Invoice {invoice.number}')

    def perform_update(self, serializer):
        invoice = serializer.instance
        if invoice.status != 'draft' or serializer.validated_data.get('reservation', invoice.reservation) != invoice.reservation:
            raise ValidationError('Only the buyer details of a draft invoice can change.')
        _check_buyer({f: serializer.validated_data.get(f, getattr(invoice, f)) for f in BUYER})
        super().perform_update(serializer)

    def perform_destroy(self, invoice):
        if invoice.status != 'draft':
            raise ValidationError('Only a draft invoice can be deleted; cancel an issued one.')
        super().perform_destroy(invoice)

    @action(detail=True, methods=['post'])
    def issue(self, request, pk=None):
        return self.transition('issued')

    @action(detail=True, methods=['post'])
    def pay(self, request, pk=None):
        return self.transition('paid')

    @action(detail=True, methods=['post'])
    def cancel(self, request, pk=None):
        return self.transition('cancelled')

    @action(detail=True)
    def xml(self, request, pk=None):
        """ponytail: a plain XML export; signing and e-invoice submission need a provider's API."""
        invoice = self.get_object()
        root = ElementTree.Element('Invoice')
        for field in ['number', 'reservation_id', 'status', 'created_at', *BUYER, 'amount', 'vat_amount']:
            ElementTree.SubElement(root, field).text = str(getattr(invoice, field))
        response = HttpResponse(ElementTree.tostring(root, encoding='utf-8', xml_declaration=True),
                                content_type='application/xml')
        response['Content-Disposition'] = f'attachment; filename="{invoice.number}.xml"'
        return response


class ServiceViewSet(Crud):
    queryset = models.ServiceCharge.objects.all()
    serializer_class = serializer_for(models.ServiceCharge)
    permission_classes = [can('services')]

    def _open(self, *days):
        for day in days:
            services.ensure_day_open(day)

    def perform_create(self, serializer):
        self._open(timezone.localdate())
        super().perform_create(serializer)

    def perform_update(self, serializer):
        self._open(timezone.localdate(serializer.instance.created_at))
        super().perform_update(serializer)

    def perform_destroy(self, obj):
        self._open(timezone.localdate(obj.created_at))
        super().perform_destroy(obj)


class ApprovalSerializer(serializers.ModelSerializer):
    requester = serializers.CharField(source='requested_by.username', default='', read_only=True)
    decider = serializers.CharField(source='decided_by.username', default='', read_only=True)

    class Meta:
        model = models.ApprovalRequest
        fields = ['id', 'kind', 'target', 'amount', 'quantity', 'reason', 'status', 'requester', 'decider',
                  'decision_note', 'created_at']
        read_only_fields = ['status', 'decision_note']


class ApprovalViewSet(mixins.CreateModelMixin, viewsets.ReadOnlyModelViewSet):
    queryset = models.ApprovalRequest.objects.select_related('requested_by', 'decided_by')
    serializer_class = ApprovalSerializer
    pagination_class = None
    WHO = {'refund': ['receptionist', 'accountant'], 'discount': ['receptionist', 'sale', 'fom'],
           'cancel': ['receptionist', 'sale'], 'withdraw': ['sale', 'fom']}

    def get_permissions(self):
        if self.action in ('approve', 'reject'):
            return [only(*APPROVERS)()]
        return [can('approvals')()]

    def create(self, request, *args, **kwargs):
        data = self.get_serializer(data=request.data)
        data.is_valid(raise_exception=True)
        d = data.validated_data
        if request.user.role not in ('admin', *self.WHO[d['kind']]):
            raise PermissionDenied('Your role cannot make this kind of request.')
        item = services.request_approval(d['kind'], d['target'], request.user, d['reason'],
                                         d.get('amount'), d.get('quantity'))
        return Response(self.get_serializer(item).data, status=201)

    def _decide(self, approve):
        item = services.decide(self.get_object(), approve, self.request.user, str(self.request.data.get('note', '')))
        return Response(self.get_serializer(item).data)

    @action(detail=True, methods=['post'])
    def approve(self, request, pk=None):
        return self._decide(True)

    @action(detail=True, methods=['post'])
    def reject(self, request, pk=None):
        return self._decide(False)


class DailyCloseViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = models.DailyClose.objects.all()
    serializer_class = serializer_for(models.DailyClose)
    permission_classes = [can('daily_close')]
    pagination_class = None

    def create(self, request):
        try:
            day = date.fromisoformat(request.data.get('date') or str(timezone.localdate()))
        except (ValueError, TypeError):
            raise ValidationError({'date': 'Use YYYY-MM-DD.'})
        close = services.close_day(day, request.user, force=bool(request.data.get('force')))
        return Response(self.get_serializer(close).data, status=201)


class OTAConfigViewSet(Crud):
    queryset = models.OTAConfig.objects.order_by('source')
    serializer_class = serializer_for(
        models.OTAConfig, read_only=['sync_status', 'last_synced_at'],
        api_key={'write_only': True}, webhook_secret={'write_only': True})
    permission_classes = [can('ota')]

    @action(detail=False, methods=['post'])
    def pull(self, request):
        services.pull_all()
        services.audit(request.user, 'ota_pull', 'all')
        return Response({'ok': True})


class SyncLogViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = models.SyncLog.objects.all()
    serializer_class = serializer_for(models.SyncLog)
    permission_classes = [can('ota')]


class ConflictViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = models.BookingConflict.objects.all()
    serializer_class = serializer_for(models.BookingConflict)
    permission_classes = [can('conflicts')]

    def _resolve(self, accept):
        conflict = self.get_object()
        services.resolve_conflict(conflict, accept, self.request.user)
        return Response(self.get_serializer(conflict).data)

    @action(detail=True, methods=['post'])
    def accept_ota(self, request, pk=None):
        return self._resolve(True)

    @action(detail=True, methods=['post'])
    def override(self, request, pk=None):
        return self._resolve(False)


class AuditLogViewSet(viewsets.ReadOnlyModelViewSet):
    class serializer_class(serializers.ModelSerializer):
        username = serializers.CharField(source='user.username', default='system', read_only=True)

        class Meta:
            model = models.AuditLog
            fields = ['id', 'username', 'action', 'target', 'detail', 'created_at']

    queryset = models.AuditLog.objects.select_related('user')
    permission_classes = [can('audit')]


class AlertViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = models.Alert.objects.all()
    serializer_class = serializer_for(models.Alert)
    permission_classes = [can('alerts')]

    @action(detail=False, methods=['post'])
    def read_all(self, request):
        models.Alert.objects.filter(is_read=False).update(is_read=True)
        return Response({'ok': True})

    @action(detail=True, methods=['post'])
    def read(self, request, pk=None):
        alert = self.get_object()
        alert.is_read = True
        alert.save()
        return Response(self.get_serializer(alert).data)


class UserSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, required=False)

    class Meta:
        model = get_user_model()
        fields = ['id', 'username', 'email', 'first_name', 'last_name', 'role', 'is_active', 'password']

    def validate_password(self, value):
        validate_password(value)
        return value

    def validate(self, attrs):
        if not self.instance and not attrs.get('password'):
            raise serializers.ValidationError({'password': 'This field is required.'})
        return attrs

    def save(self, **kwargs):
        password = self.validated_data.pop('password', None)
        user = super().save(**kwargs)
        if password:
            user.set_password(password)
            user.save()
        return user


class UserViewSet(Crud):
    """Accounts are deactivated, never deleted, to keep the audit trail."""
    queryset = get_user_model().objects.order_by('username')
    serializer_class = UserSerializer
    permission_classes = [only()]
    http_method_names = ['get', 'post', 'patch']

    def perform_create(self, serializer):
        super().perform_create(serializer)
        user = serializer.instance
        if user.email:
            send_set_password_link(user, 'Your new account',
                                   'An account has been created for you. Choose your own password here.')

    def perform_update(self, serializer):
        me = self.request.user
        data = serializer.validated_data
        if serializer.instance == me and (data.get('role', me.role) != me.role or data.get('is_active') is False):
            raise ValidationError('You cannot demote or disable your own account.')
        super().perform_update(serializer)


def _dates(request, first, second):
    try:
        return date.fromisoformat(request.query_params[first]), date.fromisoformat(request.query_params[second])
    except (KeyError, ValueError):
        raise ValidationError(f'{first} and {second} are required (YYYY-MM-DD).')


def _period(request):
    start, end = _dates(request, 'start', 'end')
    if not 0 <= (end - start).days <= 732:
        raise ValidationError('Use a range of at most two years.')
    return start, end


@api_view(['GET'])
@permission_classes([can('reports')])
def reports(request):
    start, end = _period(request)
    group = request.query_params.get('group', 'day')
    if group not in ('day', 'week', 'month'):
        raise ValidationError('Use group=day|week|month.')
    return Response({**services.report(start, end, group), 'staff': services.staff_performance(start, end)})


def _csv(name, header, rows):
    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = f'attachment; filename="{name}.csv"'
    response.write('\ufeff')  # so that Excel reads UTF-8
    writer = csv.writer(response)
    writer.writerow(header)
    for row in rows:
        # A leading quote stops spreadsheet programs from running a cell as a formula
        writer.writerow([f"'{c}" if str(c).startswith(('=', '+', '-', '@')) else c for c in row])
    return response


@api_view(['GET'])
@permission_classes([can('reports')])
def export(request):
    start, end = _period(request)
    kind = request.query_params.get('type', 'commission')
    if kind == 'staff':
        keys = ['staff', 'role', 'bookings', 'cancelled', 'revenue', 'commission']
        return _csv(f'staff-commission-{start}-{end}', keys,
                    [[r[k] for k in keys] for r in services.staff_performance(start, end)])
    if kind == 'revenue':
        data = services.report(start, end)
        return _csv(f'revenue-{start}-{end}', ['date', 'revenue'], [[r['period'], r['revenue']] for r in data['by_period']])
    rows = Reservation.objects.filter(check_in_date__range=(start, end),
                                      booking_status__in=['confirmed', 'checked_in', 'checked_out'])
    incomplete = not models.CommissionPolicy.objects.filter(start_date__lte=end, end_date__gte=start).exists()
    response = _csv(f'channel-commission-{start}-{end}',
                    ['booking', 'source', 'partner', 'check_in', 'total', 'commission'],
                    [[r.pk, r.source, r.contract.partner if r.contract else '', r.check_in_date, r.total_price,
                      r.commission_amount] for r in rows.select_related('contract')])
    if incomplete:
        response['X-Warning'] = 'No commission policy covers this period'
    return response


@api_view(['GET'])
@permission_classes([can('reservations')])
def quote(request):
    check_in, check_out = _dates(request, 'check_in_date', 'check_out_date')
    source = request.query_params.get('source', 'walk_in')
    if check_out <= check_in or (check_out - check_in).days > 365:
        raise ValidationError('Invalid date range.')
    result = []
    for room in services.free_rooms(check_in, check_out).select_related('room_type'):
        total = services.price_stay(room, check_in, check_out)
        fee = services.commission(source, total, check_in)
        result.append({'room': room.room_number, 'room_type': room.room_type.name, 'capacity': room.capacity,
                       'total': total, 'commission': fee, 'net': total - fee})
    return Response(result)


@api_view(['GET'])
@permission_classes([can('rooms')])
def room_map(request):
    day = _dates(request, 'date', 'date')[0] if 'date' in request.query_params else timezone.localdate()
    booked = dict(Reservation.objects.filter(
        booking_status__in=['pending', 'confirmed', 'checked_in'],
        check_in_date__lte=day, check_out_date__gt=day).values_list('room_id', 'booking_status'))
    blocked = set(models.RoomBlockage.objects.filter(start_date__lte=day, end_date__gte=day)
                  .values_list('room_id', flat=True))
    today = day == timezone.localdate()
    result = []
    for room in Room.objects.select_related('room_type').order_by('floor', 'room_number'):
        if room.status == 'maintenance' or room.id in blocked:
            state = 'blocked'
        elif booked.get(room.id) == 'checked_in':
            state = 'occupied'
        elif room.id in booked:
            state = 'booked'
        elif today and room.status in ('dirty', 'cleaning'):
            state = room.status
        else:
            state = 'available'
        result.append({'id': room.id, 'room_number': room.room_number, 'floor': room.floor,
                       'room_type': room.room_type.name, 'state': state, 'status': room.status})
    return Response(result)


@api_view(['GET'])
@permission_classes([can('rules')])
def rules(request):
    return Response([{'id': key, 'key': key, 'label': label, 'value': services.rule(key), 'default': default}
                     for key, (label, default) in services.RULES.items()])


@api_view(['PATCH', 'DELETE'])
@permission_classes([can('rules')])
def rule_detail(request, key):
    if key not in services.RULES:
        raise NotFound('Unknown rule.')
    old = services.rule(key)
    if request.method == 'DELETE':
        models.SystemRule.objects.filter(key=key).delete()
    else:
        try:
            value = Decimal(str(request.data.get('value'))).quantize(Decimal('0.01'))
        except ArithmeticError:
            raise ValidationError({'value': 'Enter a number.'})
        if not 0 <= value < 10 ** 9 or (key.endswith('percent') or key == 'vat_rate') and value > 100:
            raise ValidationError({'value': 'Out of range.'})
        models.SystemRule.objects.update_or_create(key=key, defaults={'value': value})
    services.audit(request.user, 'rule', key, f'{old} -> {services.rule(key)}')
    return Response({'key': key, 'value': services.rule(key)})


@api_view(['GET'])
@permission_classes([can('commissions')])
def staff_list(request):
    return Response(list(get_user_model().objects.filter(is_active=True).order_by('username').values('id', 'username')))


@api_view(['GET', 'PUT'])
@permission_classes([only()])
def permissions_matrix(request):
    if request.method == 'PUT':
        role, items = request.data.get('role'), request.data.get('permissions')
        if role not in ROLES or role == 'admin' or not isinstance(items, dict):
            raise ValidationError('Choose a role other than admin.')
        before = permissions_for(role)
        for module, rights in items.items():
            if module in DEFAULTS:
                read, write = bool(rights[0]), bool(rights[1])
                RolePermission.objects.update_or_create(
                    role=role, module=module, defaults={'can_read': read or write, 'can_write': write})
        services.audit(request.user, 'permissions', role, services.changes(before, permissions_for(role)))
    return Response({'modules': list(DEFAULTS), 'roles': {r: permissions_for(r) for r in ROLES}})


@api_view(['POST'])
@authentication_classes([])
@permission_classes([AllowAny])
def ota_webhook(request, source):
    config = models.OTAConfig.objects.filter(source=source, enabled=True).first()
    body = request.body
    signature = request.headers.get('X-Signature', '')
    expected = config and config.webhook_secret and hmac.new(
        config.webhook_secret.encode(), body, hashlib.sha256).hexdigest()
    if not expected or not hmac.compare_digest(expected.encode(), signature.encode()):
        models.SyncLog.objects.create(source=source[:20], status='failed', message='Bad webhook signature')
        return Response({'error': 'Invalid signature'}, status=401)
    try:
        data = json.loads(body)
    except ValueError:
        return Response({'error': 'Invalid JSON'}, status=400)
    return Response({'result': services.sync_booking_from_ota(source, data)})
