from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    ROLE_CHOICES = [
        ('receptionist', 'Receptionist'),
        ('fom', 'Front Office Manager'),
        ('sale', 'Sale'),
        ('accountant', 'Accountant'),
        ('admin', 'Admin'),
        ('housekeeping', 'Housekeeping'),
        ('hr', 'Human resources'),
        ('owner', 'Hotel owner'),
    ]
    
    role = models.CharField(max_length=15, choices=ROLE_CHOICES, default='receptionist')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        db_table = 'users'
        verbose_name = 'User'
        verbose_name_plural = 'Users'
    
    def __str__(self):
        return f"{self.username} ({self.role})"


class RolePermission(models.Model):
    """An admin's override of the default rights (permissions.DEFAULTS) of a role on one module."""
    role = models.CharField(max_length=15, choices=User.ROLE_CHOICES)
    module = models.CharField(max_length=30)
    can_read = models.BooleanField(default=False)
    can_write = models.BooleanField(default=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['role', 'module'], name='one_right_per_role_module')]
