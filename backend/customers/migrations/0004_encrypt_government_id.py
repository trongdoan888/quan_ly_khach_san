from django.db import migrations


def encrypt(apps, schema_editor):
    # Saving a row passes it through EncryptedCharField, which encrypts plain values
    for customer in apps.get_model('customers', 'Customer').objects.all():
        customer.save(update_fields=['government_id_number'])


class Migration(migrations.Migration):
    dependencies = [('customers', '0003_remove_customer_customers_governm_a92e8f_idx_and_more')]
    operations = [migrations.RunPython(encrypt, migrations.RunPython.noop)]
