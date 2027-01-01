from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    ROLE_CHOICES = [
        ('receptionist', 'Receptionist'),
        ('fom', 'Front Office Manager'),
        ('sale', 'Sale'),
        ('accountant', 'Accountant'),
        ('admin', 'Admin'),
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
