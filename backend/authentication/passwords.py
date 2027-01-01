"""UC03: forgotten password, and the set-password link sent to new accounts (UC04)."""
from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import default_token_generator
from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from rest_framework.decorators import api_view, authentication_classes, permission_classes, throttle_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle

from operations.services import audit

from .models import User


class ResetThrottle(AnonRateThrottle):
    rate = '10/hour'


def send_set_password_link(user, subject, intro):
    link = (f'{settings.FRONTEND_URL}/reset-password?uid={urlsafe_base64_encode(force_bytes(user.pk))}'
            f'&token={default_token_generator.make_token(user)}')
    send_mail(f'[Hotel] {subject}', f'{intro}\nUsername: {user.username}\n{link}\nThe link expires in one hour.',
              None, [user.email], fail_silently=True)


@api_view(['POST'])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([ResetThrottle])
def request_reset(request):
    email = str(request.data.get('email', '')).strip()
    users = list(User.objects.filter(email__iexact=email, is_active=True)) if email else []
    if not users:
        return Response({'detail': 'No account found.'}, status=404)
    for user in users:
        send_set_password_link(user, 'Password reset', 'Use this link to set a new password.')
    return Response({'detail': 'The reset link has been sent.'})


@api_view(['POST'])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([ResetThrottle])
def confirm_reset(request):
    try:
        user = User.objects.get(pk=urlsafe_base64_decode(str(request.data.get('uid', ''))).decode(), is_active=True)
    except (User.DoesNotExist, ValueError):
        user = None
    if not user or not default_token_generator.check_token(user, str(request.data.get('token', ''))):
        return Response({'detail': 'The link is invalid or has expired.'}, status=400)
    password = str(request.data.get('password', ''))
    try:
        validate_password(password, user)
    except ValidationError as exc:
        return Response({'password': exc.messages}, status=400)
    user.set_password(password)
    user.save()
    audit(user, 'password_reset', f'User {user.pk}')
    if user.email:
        send_mail('[Hotel] Password changed', 'Your password has just been changed.', None, [user.email], fail_silently=True)
    return Response({'detail': 'Password updated.'})
