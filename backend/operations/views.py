import hashlib
import hmac
import json
import uuid
from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import ProtectedError
from django.utils import timezone
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action, api_view, authentication_classes, permission_classes
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import exception_handler

from authentication.permissions import roles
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
        obj = serializer.save()
        services.audit(self.request.user, 'update', f'{type(obj).__name__} {obj.pk}')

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
    permission_classes = [roles(read=['receptionist', 'fom', 'sale'], write=['receptionist', 'fom'])]


class DynamicPriceViewSet(Crud):
    queryset = models.DynamicPrice.objects.order_by('-start_date')
    serializer_class = serializer_for(models.DynamicPrice)
    permission_classes = [roles()]


class PolicyViewSet(Crud):
    queryset = models.CommissionPolicy.objects.order_by('source', '-start_date')
    serializer_class = serializer_for(models.CommissionPolicy)
    permission_classes = [roles(read=['fom', 'sale', 'accountant'])]


class ContractViewSet(Crud):
    queryset = models.Contract.objects.order_by('-id')
    serializer_class = serializer_for(models.Contract, read_only=['status'])
    permission_classes = [roles(read=['receptionist', 'fom', 'sale', 'accountant'], write=['fom', 'sale'])]

    @action(detail=True, methods=['post'])
    def activate(self, request, pk=None):
        return self.transition('active')

    @action(detail=True, methods=['post'])
    def terminate(self, request, pk=None):
        return self.transition('terminated')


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
    permission_classes = ContractViewSet.permission_classes


class PaymentViewSet(Audited, mixins.CreateModelMixin, viewsets.ReadOnlyModelViewSet):
    queryset = models.Payment.objects.all()
    serializer_class = serializer_for(models.Payment, read_only=['refund_status'])
    pagination_class = None
    filterset_fields = ['reservation', 'refund_status']

    def get_permissions(self):
        writers = {'approve_refund': ['fom'], 'reject_refund': ['fom']}.get(self.action, ['accountant'])
        return [roles(read=['receptionist', 'fom', 'accountant'], write=writers)()]

    def perform_create(self, serializer):
        if serializer.validated_data.get('status') == 'refunded':
            raise ValidationError('Refunds need a request and FOM approval.')
        super().perform_create(serializer)

    def _refund(self, required, new):
        payment = self.get_object()
        if payment.status != 'completed' or payment.refund_status not in required:
            raise ValidationError('Not allowed in the current refund state.')
        payment.refund_status = new
        if new == 'approved':
            payment.status = 'refunded'
        payment.save()
        services.audit(self.request.user, f'refund_{new}', f'Payment {payment.pk}', payment.amount)
        return Response(self.get_serializer(payment).data)

    @action(detail=True, methods=['post'])
    def request_refund(self, request, pk=None):
        return self._refund(['', 'rejected'], 'requested')

    @action(detail=True, methods=['post'])
    def approve_refund(self, request, pk=None):
        return self._refund(['requested'], 'approved')

    @action(detail=True, methods=['post'])
    def reject_refund(self, request, pk=None):
        return self._refund(['requested'], 'rejected')


class InvoiceViewSet(Crud):
    queryset = models.Invoice.objects.all()
    serializer_class = serializer_for(models.Invoice, read_only=['status'])
    permission_classes = [roles(read=['fom', 'sale', 'accountant'], write=['accountant'])]
    http_method_names = ['get', 'post']

    def perform_create(self, serializer):
        reservation = serializer.validated_data['reservation']
        if reservation.booking_status == 'cancelled' or not reservation.total_price:
            raise ValidationError('This booking has nothing to invoice.')
        if reservation.invoices.exclude(status='cancelled').exists():
            raise ValidationError('This booking already has an invoice.')
        invoice = serializer.save(
            number=f'INV-{timezone.localdate():%Y%m}-{uuid.uuid4().hex[:8].upper()}',
            amount=reservation.total_price, vat_amount=services.vat_of(reservation.total_price))
        services.audit(self.request.user, 'create', f'Invoice {invoice.number}')

    @action(detail=True, methods=['post'])
    def issue(self, request, pk=None):
        return self.transition('issued')

    @action(detail=True, methods=['post'])
    def pay(self, request, pk=None):
        return self.transition('paid')

    @action(detail=True, methods=['post'])
    def cancel(self, request, pk=None):
        return self.transition('cancelled')


class OTAConfigViewSet(Crud):
    queryset = models.OTAConfig.objects.order_by('source')
    serializer_class = serializer_for(
        models.OTAConfig, read_only=['sync_status', 'last_synced_at'],
        api_key={'write_only': True}, webhook_secret={'write_only': True})
    permission_classes = [roles()]

    @action(detail=False, methods=['post'])
    def pull(self, request):
        services.pull_all()
        services.audit(request.user, 'ota_pull', 'all')
        return Response({'ok': True})


class SyncLogViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = models.SyncLog.objects.all()
    serializer_class = serializer_for(models.SyncLog)
    permission_classes = [roles()]


class ConflictViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = models.BookingConflict.objects.all()
    serializer_class = serializer_for(models.BookingConflict)
    permission_classes = [roles(read=['fom'], write=['fom'])]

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
    permission_classes = [roles(read=['fom', 'accountant'])]


class AlertViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = models.Alert.objects.all()
    serializer_class = serializer_for(models.Alert)
    permission_classes = [roles(read=['receptionist', 'fom', 'accountant'], write=['receptionist', 'fom'])]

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
    permission_classes = [roles()]
    http_method_names = ['get', 'post', 'patch']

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


@api_view(['GET'])
@permission_classes([roles(read=['receptionist', 'fom', 'sale', 'accountant'])])
def reports(request):
    start, end = _dates(request, 'start', 'end')
    group = request.query_params.get('group', 'day')
    if group not in ('day', 'week', 'month') or not 0 <= (end - start).days <= 732:
        raise ValidationError('Use group=day|week|month and a range of at most two years.')
    return Response(services.report(start, end, group))


@api_view(['GET'])
@permission_classes([roles(read=['receptionist', 'fom', 'sale', 'accountant'])])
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
@permission_classes([roles(read=['receptionist', 'fom', 'sale'])])
def room_map(request):
    day = _dates(request, 'date', 'date')[0] if 'date' in request.query_params else timezone.localdate()
    booked = dict(Reservation.objects.filter(
        booking_status__in=['pending', 'confirmed', 'checked_in'],
        check_in_date__lte=day, check_out_date__gt=day).values_list('room_id', 'booking_status'))
    blocked = set(models.RoomBlockage.objects.filter(start_date__lte=day, end_date__gte=day)
                  .values_list('room_id', flat=True))
    result = []
    for room in Room.objects.select_related('room_type').order_by('floor', 'room_number'):
        if room.status == 'maintenance' or room.id in blocked:
            state = 'blocked'
        elif booked.get(room.id) == 'checked_in':
            state = 'occupied'
        elif room.id in booked:
            state = 'booked'
        else:
            state = 'available'
        result.append({'id': room.id, 'room_number': room.room_number, 'floor': room.floor,
                       'room_type': room.room_type.name, 'state': state})
    return Response(result)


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
