"""Personal identifiers are encrypted in the database (AES-SIV: deterministic, so unique checks still work)."""
import base64
import hashlib

from cryptography.hazmat.primitives.ciphers.aead import AESSIV
from django.conf import settings
from django.db import models

PREFIX = 'enc:'


def _cipher():
    return AESSIV(hashlib.sha512(settings.FIELD_ENCRYPTION_KEY.encode()).digest())


class EncryptedCharField(models.CharField):
    def get_prep_value(self, value):
        value = super().get_prep_value(value)
        if not value or value.startswith(PREFIX):
            return value
        return PREFIX + base64.urlsafe_b64encode(_cipher().encrypt(value.encode(), None)).decode()

    def from_db_value(self, value, expression, connection):
        if not value or not value.startswith(PREFIX):
            return value
        return _cipher().decrypt(base64.urlsafe_b64decode(value[len(PREFIX):]), None).decode()
