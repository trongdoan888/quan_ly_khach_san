import hashlib
import hmac
import json
from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from authentication.models import User
from customers.models import Customer
from reservations.models import Reservation
from rooms.models import Room, RoomType

from . import services
from .models import (Alert, Allotment, AuditLog, BookingConflict, CommissionPolicy, Contract, DynamicPrice,
                     OTAConfig, RoomBlockage)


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
        self.assertEqual(self.patch(number, 'fom', booking_status='cancelled').status_code, 200)
        self.rooms[0].refresh_from_db()
        self.assertEqual(self.rooms[0].status, 'available')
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
        self.assertEqual(accountant.post(url + 'request_refund/').status_code, 200)
        self.assertEqual(fom.post(url + 'approve_refund/').data['status'], 'refunded')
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
