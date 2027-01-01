from rest_framework import serializers
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from rest_framework.exceptions import AuthenticationFailed
from .models import User
from .permissions import permissions_for


class UserSerializer(serializers.ModelSerializer):
    permissions = serializers.SerializerMethodField()

    def get_permissions(self, user):
        return permissions_for(user.role)

    class Meta:
        model = User
        fields = ['id', 'username', 'email', 'first_name', 'last_name', 'role', 'created_at', 'permissions']
        # role is assigned by an admin, never by the user
        read_only_fields = ['id', 'role', 'created_at']


class CustomTokenObtainPairSerializer(TokenObtainPairSerializer):
    @classmethod
    def get_token(cls, user):
        token = super().get_token(user)
        token['username'] = user.username
        token['role'] = user.role
        token['email'] = user.email
        return token
    
    def validate(self, attrs):
        # Say that an account is locked only to someone who knows its password
        account = User.objects.filter(username=attrs.get('username'), is_active=False).first()
        if account and account.check_password(attrs.get('password', '')):
            raise AuthenticationFailed('This account is locked. Please contact the administrator.')
        data = super().validate(attrs)
        # Add user information to the response
        user = self.user
        data['user'] = {
            'id': user.id,
            'username': user.username,
            'email': user.email,
            'first_name': user.first_name,
            'last_name': user.last_name,
            'role': user.role,
            'permissions': permissions_for(user.role),
        }
        return data