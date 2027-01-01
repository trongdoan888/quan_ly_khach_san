from django.test import TestCase
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient
from rest_framework import status
from .models import User

User = get_user_model()


class AuthenticationTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user_data = {
            'username': 'testuser',
            'email': 'test@example.com',
            'password': 'testpass123',
            'first_name': 'Test',
            'last_name': 'User',
        }

    def test_public_registration_is_closed(self):
        response = self.client.post('/api/auth/register/', {**self.user_data, 'role': 'admin'})
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_cannot_escalate_own_role(self):
        user = User.objects.create_user(username='u', password='testpass123')
        self.client.force_authenticate(user)
        self.client.patch('/api/auth/profile/', {'role': 'admin'})
        user.refresh_from_db()
        self.assertEqual(user.role, 'receptionist')

    def test_role_permissions(self):
        accountant = User.objects.create_user(username='a', password='x', role='accountant')
        self.client.force_authenticate(accountant)
        self.assertEqual(self.client.get('/api/rooms/').status_code, 403)
        self.assertEqual(self.client.get('/api/reservations/').status_code, 200)
        self.assertEqual(self.client.post('/api/reservations/', {}).status_code, 403)
        self.assertEqual(self.client.post('/api/customers/', {}).status_code, 403)
        staff = User.objects.create_user(username='s', password='x', is_staff=True)
        self.client.force_authenticate(staff)
        self.assertEqual(self.client.delete('/api/rooms/types/1/').status_code, 403)

    def test_user_login(self):
        """Test user login"""
        # Create user first
        user = User.objects.create_user(
            username='testuser',
            email='test@example.com',
            password='testpass123',
            role='receptionist'
        )
        
        response = self.client.post('/api/auth/login/', {
            'username': 'testuser',
            'password': 'testpass123'
        })
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn('access', response.data)
        self.assertIn('refresh', response.data)

    def test_user_login_invalid_credentials(self):
        """Test login with invalid credentials"""
        response = self.client.post('/api/auth/login/', {
            'username': 'testuser',
            'password': 'wrongpass'
        })
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_protected_route_without_auth(self):
        """Test accessing protected route without authentication"""
        response = self.client.get('/api/auth/profile/')
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_protected_route_with_auth(self):
        """Test accessing protected route with authentication"""
        user = User.objects.create_user(
            username='testuser',
            email='test@example.com',
            password='testpass123',
            role='receptionist'
        )
        
        # Login
        login_response = self.client.post('/api/auth/login/', {
            'username': 'testuser',
            'password': 'testpass123'
        })
        token = login_response.data['access']
        
        # Access protected route
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token}')
        response = self.client.get('/api/auth/profile/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['username'], 'testuser')