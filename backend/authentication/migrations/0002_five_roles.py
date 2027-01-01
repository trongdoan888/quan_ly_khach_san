from django.db import migrations, models


def staff_to_receptionist(apps, schema_editor):
    apps.get_model('authentication', 'User').objects.filter(role='staff').update(role='receptionist')


class Migration(migrations.Migration):
    dependencies = [('authentication', '0001_initial')]

    operations = [
        migrations.AlterField(
            model_name='user',
            name='role',
            field=models.CharField(
                choices=[
                    ('receptionist', 'Receptionist'), ('fom', 'Front Office Manager'),
                    ('sale', 'Sale'), ('accountant', 'Accountant'), ('admin', 'Admin'),
                ],
                default='receptionist', max_length=15,
            ),
        ),
        migrations.RunPython(staff_to_receptionist, migrations.RunPython.noop),
    ]
