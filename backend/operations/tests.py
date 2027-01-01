import hashlib
import hmac
import json
from datetime import timedelta
from decimal import Decimal

from django.core import mail
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import TestCase, override_settings
from unittest.mock import patch
from django.utils import timezone
from rest_framework.test import APIClient

from authentication.models import User
from customers.models import Customer
from reservations.models import Reservation
from rooms.models import Room, RoomType

from . import services
from .models import (Alert, Allotment, AuditLog, BookingConflict, CommissionPolicy, Contract, DynamicPrice,
                     OTAConfig, RoomBlockage)
from .models import ApprovalRequest, DailyClose, Payment, Quotation, ServiceCharge


class Base(TestCase):
    def setUp(self):
        self.today = timezone.localdate()
        self.kind = RoomType.objects.create(name='Standard', base_price=100)
        self.rooms = [Room.objects.create(room_number=n, room_type=self.kind, floor=1, capacity=2,
                                          price_per_night=100) for n in ('101', '102')]
        self.customer = Customer.objects.create(full_name='A', email='a@x.vn', phone='0900000000',
                                                address='HN', government_id_number='1')
        self.users = {r: User.objects.create_user(username=r, password='x', role=r)
                      for r in ('receptionist', 'fom', 'sale', 'accountant', 'admin')}

    def client_for(self, role):
        client = APIClient()
        client.force_authenticate(self.users[role])
        return client

    def day(self, n):
        return self.today + timedelta(days=n)

    def book(self, role='receptionist', start=0, end=2, room=0, **extra):
        return self.client_for(role).post('/api/reservations/', {
            'customer': self.customer.pk, 'room': self.rooms[room].pk, 'number_of_guests': 1,
            'check_in_date': self.day(start), 'check_out_date': self.day(end), **extra})

    def patch(self, number, role='receptionist', **data):
        return self.client_for(role).patch(f'/api/reservations/{number}/', data)


class BookingTests(Base):
    def test_price_commission_lifecycle_and_approval(self):
        DynamicPrice.objects.create(room_type=self.kind, price=150, start_date=self.day(1), end_date=self.day(1))
        CommissionPolicy.objects.create(source='agent', percent=10, start_date=self.day(-1), end_date=self.day(30))
        r = self.book(source='agent', booking_status='confirmed')
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual((r.data['total_price'], r.data['commission_amount']), ('250.00', '25.00'))
        number = r.data['reservation_number']
        self.assertEqual(self.patch(number, total_price=1).status_code, 403)
        self.assertEqual(self.patch(number, booking_status='checked_out').status_code, 400)
        self.assertEqual(self.patch(number, booking_status='checked_in').status_code, 200)
        self.rooms[0].refresh_from_db()
        self.assertEqual(self.rooms[0].status, 'occupied')
        self.assertEqual(self.patch(number, booking_status='cancelled').status_code, 403)
        self.assertEqual(self.patch(number, 'fom', booking_status='cancelled').status_code, 400)  # no reason
        self.assertEqual(self.patch(number, 'fom', booking_status='cancelled', cancel_reason='left').status_code, 200)
        self.rooms[0].refresh_from_db()
        self.assertEqual(self.rooms[0].status, 'dirty')
        self.assertTrue(AuditLog.objects.filter(action='denied').exists())

    def test_blockage_and_double_booking(self):
        RoomBlockage.objects.create(room=self.rooms[0], reason='paint', start_date=self.day(0), end_date=self.day(0))
        self.assertEqual(self.book().status_code, 400)
        self.assertEqual(self.book(start=1, end=3).status_code, 201)
        self.assertEqual(self.book(start=2, end=4).status_code, 400)

    def test_allotment_is_held_then_released(self):
        contract = Contract.objects.create(partner='TA', status='active', start_date=self.day(0), end_date=self.day(60))
        a = Allotment.objects.create(contract=contract, room_type=self.kind, committed=1, cutoff_date=self.day(5),
                                     start_date=self.day(0), end_date=self.day(30))
        self.assertEqual(self.book(start=10, end=12).status_code, 201)
        self.assertEqual(self.book(start=10, end=12, room=1).status_code, 400)  # held for the partner
        partner = self.book(start=10, end=12, room=1, contract=contract.pk)
        self.assertEqual(partner.status_code, 201, partner.data)
        self.assertEqual(a.used(), 1)
        self.assertEqual(services.release_expired_allotments(self.day(6)), 1)
        self.assertEqual(Reservation.objects.get(pk=partner.data['reservation_number']).booking_status, 'cancelled')


class MoneyTests(Base):
    def test_payment_refund_invoice_report(self):
        number = self.book(booking_status='confirmed').data['reservation_number']
        accountant, fom = self.client_for('accountant'), self.client_for('fom')
        p = accountant.post('/api/payments/', {'reservation': number, 'amount': 200, 'method': 'cash'})
        self.assertEqual(p.status_code, 201, p.data)
        url = f"/api/payments/{p.data['id']}/"
        self.assertEqual(accountant.post(url + 'approve_refund/').status_code, 403)
        self.assertEqual(fom.post(url + 'approve_refund/').status_code, 400)  # not requested yet
        self.assertEqual(accountant.post(url + 'request_refund/').status_code, 400)  # no reason
        self.assertEqual(accountant.post(url + 'request_refund/', {'reason': 'guest left'}).status_code, 200)
        self.assertEqual(accountant.post(url + 'refund/').status_code, 400)  # not approved yet
        self.assertEqual(fom.post(url + 'approve_refund/').data['refund_status'], 'approved')
        self.assertEqual(accountant.post(url + 'refund/').data['status'], 'refunded')
        inv = accountant.post('/api/invoices/', {'reservation': number})
        self.assertEqual(inv.status_code, 201, inv.data)
        self.assertEqual((inv.data['amount'], inv.data['vat_amount']), ('200.00', '20.00'))
        self.assertEqual(accountant.post(f"/api/invoices/{inv.data['id']}/pay/").status_code, 400)
        self.assertEqual(accountant.post(f"/api/invoices/{inv.data['id']}/issue/").status_code, 200)
        report = services.report(self.day(0), self.day(1))
        self.assertEqual((report['revenue'], report['adr'], report['revpar'], report['occupancy']),
                         (200.0, 100.0, 50.0, 50.0))

    def test_policy_overlap_rejected(self):
        data = {'source': 'agent', 'percent': 5, 'start_date': self.day(0), 'end_date': self.day(9)}
        admin = self.client_for('admin')
        self.assertEqual(admin.post('/api/policies/', data).status_code, 201)
        self.assertEqual(admin.post('/api/policies/', data).status_code, 400)


class OTATests(Base):
    def data(self, booking_id, **extra):
        return {'ota_booking_id': booking_id, 'room_type': 'Standard', 'guest_name': 'G',
                'guest_email': f'{booking_id}@x.com', 'check_in_date': self.day(1).isoformat(),
                'check_out_date': self.day(3).isoformat(), **extra}

    def test_sync_conflict_and_resolution(self):
        self.assertEqual(services.sync_booking_from_ota('expedia', self.data('a')), 'success')
        self.assertEqual(services.sync_booking_from_ota('expedia', self.data('a')), 'skipped')
        self.assertEqual(services.sync_booking_from_ota('expedia', self.data('b')), 'success')
        self.assertEqual(services.sync_booking_from_ota('expedia', self.data('c')), 'conflict')
        self.assertEqual(services.sync_booking_from_ota('expedia', {'x': 1}), 'failed')
        conflict = BookingConflict.objects.get()
        with self.assertRaises(ValidationError):
            services.resolve_conflict(conflict, True, self.users['fom'])  # still full
        services.sync_booking_from_ota('expedia', self.data('a', cancelled=True))
        url = f'/api/conflicts/{conflict.pk}/accept_ota/'
        self.assertEqual(self.client_for('receptionist').post(url).status_code, 403)
        self.assertEqual(self.client_for('fom').post(url).status_code, 200)
        self.assertTrue(Reservation.objects.filter(ota_booking_id='c').exists())
        self.assertTrue(Alert.objects.filter(kind='conflict').exists())

    def test_conflict_uses_latest_ota_data(self):
        stale = self.data('z', room_type='Gone')
        OTAConfig.objects.create(source='expedia', hotel_id='1', simulated_feed=[self.data('z')])
        self.assertEqual(services.sync_booking_from_ota('expedia', stale), 'success')
        self.assertFalse(BookingConflict.objects.exists())

    def test_agoda_order_raises_alert_for_the_front_desk(self):
        self.assertEqual(services.sync_booking_from_ota('agoda', self.data('ag')), 'success')
        desk = self.client_for('receptionist')
        self.assertEqual(desk.get('/api/alerts/').data['results'][0]['kind'], 'new_booking')
        self.assertEqual(desk.post('/api/alerts/read_all/').status_code, 200)
        self.assertFalse(Alert.objects.filter(is_read=False).exists())
        self.assertEqual(self.client_for('sale').get('/api/alerts/').status_code, 403)

    def test_webhook_signature(self):
        OTAConfig.objects.create(source='expedia', hotel_id='1', webhook_secret='s3')
        body = json.dumps(self.data('w')).encode()
        post = lambda sig: APIClient().post('/api/ota/webhook/expedia/', body,
                                            content_type='application/json', HTTP_X_SIGNATURE=sig)
        self.assertEqual(post('bad').status_code, 401)
        good = hmac.new(b's3', body, hashlib.sha256).hexdigest()
        self.assertEqual(post(good).data['result'], 'success')


class AdminTests(Base):
    def test_admin_manages_users(self):
        admin = self.client_for('admin')
        r = admin.post('/api/users/', {'username': 'new', 'password': 'Str0ng!pass99', 'role': 'sale'})
        self.assertEqual(r.status_code, 201, r.data)
        self.assertTrue(User.objects.get(username='new').check_password('Str0ng!pass99'))
        self.assertEqual(self.client_for('fom').get('/api/users/').status_code, 403)
        self.assertEqual(admin.patch(f"/api/users/{self.users['admin'].pk}/", {'role': 'sale'}).status_code, 400)

    def test_read_endpoints(self):
        admin = self.client_for('admin')
        for url in ['blockages/', 'prices/', 'contracts/', 'allotments/', 'payments/', 'invoices/', 'ota-configs/',
                    'sync-logs/', 'conflicts/', 'audit-logs/', 'alerts/', 'room-map/',
                    f'quote/?check_in_date={self.day(1)}&check_out_date={self.day(2)}',
                    f'reports/?start={self.day(0)}&end={self.day(9)}&group=month']:
            self.assertEqual(admin.get('/api/' + url).status_code, 200, url)


class ReportRequirementTests(Base):
    """One check per use case that the report asks for."""

    def test_uc03_password_reset(self):
        User.objects.filter(username='sale').update(email='sale@x.vn')
        anon = APIClient()
        self.assertEqual(anon.post('/api/auth/password-reset/', {'email': 'nobody@x.vn'}).status_code, 404)
        self.assertEqual(anon.post('/api/auth/password-reset/', {'email': 'sale@x.vn'}).status_code, 200)
        query = dict(p.split('=') for p in mail.outbox[-1].body.split('?')[1].split()[0].split('&'))
        data = {**query, 'password': 'Br4nd!new-pass'}
        self.assertEqual(anon.post('/api/auth/password-reset/confirm/', data).status_code, 200)
        self.assertEqual(anon.post('/api/auth/password-reset/confirm/', data).status_code, 400)  # single use
        self.assertTrue(User.objects.get(username='sale').check_password('Br4nd!new-pass'))

    def test_uc05_permissions_apply_immediately(self):
        sale, admin = self.client_for('sale'), self.client_for('admin')
        self.assertEqual(sale.get('/api/payments/').status_code, 403)
        r = admin.put('/api/permissions/', {'role': 'sale', 'permissions': {'payments': [True, False]}}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(sale.get('/api/payments/').status_code, 200)
        self.assertEqual(self.client_for('fom').get('/api/permissions/').status_code, 403)

    def test_uc06_07_30_room_map_quick_booking_and_cleaning(self):
        desk = self.client_for('receptionist')
        r = desk.post('/api/reservations/quick/', {'room': self.rooms[0].pk, 'nights': 2, 'guest_name': 'Walk In'})
        self.assertEqual(r.status_code, 201, r.data)
        booking = Reservation.objects.get(pk=r.data['reservation_number'])
        self.assertEqual((booking.booking_status, booking.total_price), ('pending', Decimal('200')))
        self.assertEqual(desk.post('/api/reservations/quick/', {'room': self.rooms[0].pk, 'guest_name': 'B'}).status_code, 400)
        maid = User.objects.create_user(username='hk', password='x', role='housekeeping')
        client = APIClient()
        client.force_authenticate(maid)
        url = f'/api/rooms/{self.rooms[1].pk}/'
        self.assertEqual(client.patch(url, {'status': 'dirty'}).status_code, 200)
        self.assertEqual(client.patch(url, {'floor': 9}).status_code, 403)
        self.assertEqual(client.get('/api/reservations/').status_code, 403)
        self.assertEqual(client.get('/api/room-map/').data[1]['state'], 'dirty')

    def test_uc09_11_surcharge_cancel_fee_and_balance(self):
        number = self.book(start=1, end=3, booking_status='confirmed', extra_adults=1, airport_transfer='pickup4').data
        self.assertEqual(Decimal(number['surcharge']), Decimal(150000 * 2 + 450000))
        number = number['reservation_number']
        r = self.patch(number, booking_status='cancelled', cancel_reason='change of plan')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(Decimal(r.data['cancel_fee']), Decimal('60.00'))  # 30% of 200, inside 3 days
        self.assertEqual(Decimal(r.data['balance']), Decimal('60.00'))
        self.assertEqual(self.patch(number, number_of_guests=2).status_code, 400)  # finished booking

    def test_uc14_15_quotation_to_contract_with_document(self):
        sale = self.client_for('sale')
        q = sale.post('/api/quotations/', {
            'partner': 'TA', 'room_type': self.kind.pk, 'rooms': 2, 'check_in_date': self.day(5),
            'check_out_date': self.day(8), 'nightly_price': 90, 'valid_until': self.day(3)})
        self.assertEqual(q.status_code, 201, q.data)
        self.assertEqual((q.data['total'], q.data['status']), ('540.00', 'new'))
        url = f"/api/quotations/{q.data['id']}/"
        self.assertEqual(sale.post(url + 'create_contract/').status_code, 400)
        self.assertEqual(sale.post(url + 'send/').status_code, 200)
        self.assertEqual(sale.post(url + 'accept/').status_code, 200)
        contract = sale.post(url + 'create_contract/').data['contract']
        url = f'/api/contracts/{contract}/'
        self.assertEqual(sale.post(url + 'activate/').status_code, 400)  # no document
        with override_settings(MEDIA_ROOT=self.tmp()):
            upload = SimpleUploadedFile('signed.pdf', b'%PDF-1.4')
            self.assertEqual(sale.post(url + 'attach/', {'file': upload}, format='multipart').status_code, 200)
            self.assertEqual(sale.post(url + 'activate/').status_code, 200)
            download = sale.get(url + 'document/')
            self.assertEqual(b''.join(download.streaming_content), b'%PDF-1.4')
            download.close()

    def tmp(self):
        import shutil
        import tempfile
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        return folder

    def test_uc16_17_26_allotment_limit_and_withdraw(self):
        contract = Contract.objects.create(partner='TA', status='active', start_date=self.day(0), end_date=self.day(60))
        data = {'contract': contract.pk, 'room_type': self.kind.pk, 'committed': 3, 'cutoff_date': self.day(5),
                'start_date': self.day(1), 'end_date': self.day(9)}
        sale, fom = self.client_for('sale'), self.client_for('fom')
        self.assertEqual(sale.post('/api/allotments/', data).status_code, 400)  # only two rooms exist
        pk = sale.post('/api/allotments/', {**data, 'committed': 2}).data['id']
        r = sale.post('/api/approvals/', {'kind': 'withdraw', 'target': pk, 'quantity': 1, 'reason': 'fewer guests'})
        self.assertEqual(r.status_code, 201, r.data)
        url = f"/api/approvals/{r.data['id']}/approve/"
        self.assertEqual(sale.post(url).status_code, 403)
        self.assertEqual(fom.post(url).status_code, 200)
        self.assertEqual(Allotment.objects.get(pk=pk).committed, 1)
        self.assertEqual(fom.post(url).status_code, 400)  # already decided

    def test_uc18_27_staff_commission_and_export(self):
        CommissionPolicy.objects.create(staff=self.users['sale'], percent=5, bonus=10,
                                        start_date=self.day(-1), end_date=self.day(30))
        self.assertEqual(self.book('sale', booking_status='confirmed').status_code, 201)
        accountant = self.client_for('accountant')
        period = f'start={self.day(0)}&end={self.day(9)}'
        staff = accountant.get('/api/reports/?' + period).data['staff']
        self.assertEqual((staff[0]['staff'], staff[0]['commission']), ('sale', Decimal('20.00')))
        body = accountant.get(f'/api/export/?type=staff&{period}').content.decode('utf-8-sig')
        self.assertIn('sale,sale,1,0,200', body)

    def test_uc19_21_payment_limit_and_vat_invoice(self):
        number = self.book(booking_status='confirmed').data['reservation_number']
        desk, accountant = self.client_for('receptionist'), self.client_for('accountant')
        pay = {'reservation': number, 'amount': 500, 'method': 'cash'}
        self.assertEqual(desk.post('/api/payments/', pay).status_code, 400)
        self.assertEqual(desk.post('/api/payments/', {**pay, 'amount': 200}).status_code, 201)
        ServiceCharge.objects.create(reservation_id=number, description='laundry', amount=50)
        self.assertEqual(accountant.post('/api/invoices/', {'reservation': number, 'is_vat_invoice': True}).status_code, 400)
        inv = accountant.post('/api/invoices/', {'reservation': number, 'is_vat_invoice': True, 'company_name': 'ACME',
                                                 'tax_code': '0101', 'address': 'HN'})
        self.assertEqual((inv.status_code, inv.data['amount']), (201, '250.00'))
        self.assertIn(b'<tax_code>0101</tax_code>', accountant.get(f"/api/invoices/{inv.data['id']}/xml/").content)

    def test_uc22_day_close_locks_the_day(self):
        number = self.book(booking_status='confirmed').data['reservation_number']
        accountant = self.client_for('accountant')
        Payment.objects.create(reservation_id=number, amount=1, method='cash', status='pending')
        self.assertEqual(accountant.post('/api/daily-closes/', {}).status_code, 400)
        r = accountant.post('/api/daily-closes/', {'force': True})
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual((r.data['room_revenue'], r.data['room_nights']), ('100.00', 1))
        self.assertEqual(accountant.post('/api/payments/', {'reservation': number, 'amount': 1, 'method': 'cash'}).status_code, 400)
        self.assertEqual(self.patch(number, 'fom', total_price=1).status_code, 400)
        self.assertEqual(DailyClose.objects.count(), 1)

    def test_uc24_25_28_audit_alerts_and_rules(self):
        admin = self.client_for('admin')
        self.assertEqual(admin.patch('/api/rules/discount_alert_percent/', {'value': 10}).status_code, 200)
        self.assertEqual(admin.patch('/api/rules/vat_rate/', {'value': 500}).status_code, 400)
        number = self.book(booking_status='confirmed').data['reservation_number']
        self.assertEqual(self.patch(number, 'fom', total_price=100).status_code, 200)
        self.assertTrue(Alert.objects.filter(kind='deep_discount').exists())
        entry = AuditLog.objects.filter(action='update', target=number).first()
        self.assertIn('total_price: 200.00 -> 100', entry.detail)
        with self.assertRaises(ValidationError):
            entry.delete()

    def test_uc26_discount_request(self):
        number = self.book().data['reservation_number']
        desk = self.client_for('receptionist')
        r = desk.post('/api/approvals/', {'kind': 'discount', 'target': number, 'amount': 150, 'reason': 'regular'})
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(self.client_for('fom').post(f"/api/approvals/{r.data['id']}/approve/").status_code, 200)
        self.assertEqual(Reservation.objects.get(pk=number).total_price, Decimal('150'))
        self.assertEqual(ApprovalRequest.objects.get().status, 'approved')

    def test_government_id_is_encrypted_at_rest(self):
        with connection.cursor() as cursor:
            cursor.execute('SELECT government_id_number FROM customers')
            self.assertTrue(cursor.fetchone()[0].startswith('enc:'))
        self.assertEqual(Customer.objects.get(government_id_number='1').government_id_number, '1')


class Beds24Tests(Base):
    def fake(self, status='confirmed'):
        booking = {'id': 77, 'roomId': 5, 'status': status, 'arrival': self.day(1).isoformat(),
                   'departure': self.day(3).isoformat(), 'numAdult': 2, 'numChild': 0, 'firstName': 'Lan',
                   'lastName': 'Tran', 'email': '', 'price': 999}

        def call(path, headers, params=None):
            if path == '/authentication/token':
                return {'token': 't'}
            data = [{'roomTypes': [{'id': 5, 'name': 'standard'}]}] if path == '/properties' else [booking]
            return {'data': data, 'pages': {'nextPageExists': False}}
        return patch('operations.beds24._call', side_effect=call)

    def post(self, key='k3y'):
        return APIClient().post('/api/ota/beds24/', {'booking': {'id': 77}}, format='json', HTTP_X_WEBHOOK_KEY=key)

    def test_webhook_fetches_creates_and_cancels(self):
        OTAConfig.objects.create(source='beds24', hotel_id='1', api_key='refresh', webhook_secret='k3y')
        self.assertEqual(self.post('wrong').status_code, 401)
        with self.fake():
            self.assertEqual(self.post().data['result'], ['success'])
            self.assertEqual(self.post().data['result'], ['skipped'])
        booking = Reservation.objects.get(source='beds24', ota_booking_id='77')
        self.assertEqual((booking.total_price, booking.number_of_guests), (Decimal('999'), 2))
        with self.fake('cancelled'):
            services.pull_all()
        booking.refresh_from_db()
        self.assertEqual(booking.booking_status, 'cancelled')

    def test_unreachable_api_is_reported(self):
        OTAConfig.objects.create(source='beds24', hotel_id='1', api_key='refresh', webhook_secret='k3y')
        with patch('operations.beds24._call', side_effect=OSError('offline')):
            self.assertEqual(self.post().status_code, 502)
        self.assertTrue(Alert.objects.filter(kind='sync_failed').exists())
