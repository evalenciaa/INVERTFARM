from django.db import migrations


def retirar_antibioticos_a_medico(apps, schema_editor):
    Group = apps.get_model('auth', 'Group')
    Permission = apps.get_model('auth', 'Permission')

    grupo = Group.objects.filter(name='Médico').first()
    permiso = Permission.objects.filter(
        content_type__app_label='farmacia',
        codename='view_inventario_antibioticos',
    ).first()
    if grupo and permiso:
        grupo.permissions.remove(permiso)


class Migration(migrations.Migration):

    dependencies = [
        ('farmacia', '0024_eliminar_permiso_colectivo_duplicado'),
    ]

    operations = [
        migrations.RunPython(retirar_antibioticos_a_medico, migrations.RunPython.noop),
    ]
