from django.db import migrations


def otorgar_consulta_antibioticos_a_medico(apps, schema_editor):
    Group = apps.get_model('auth', 'Group')
    Permission = apps.get_model('auth', 'Permission')

    grupo = Group.objects.filter(name='Médico').first()
    permiso = Permission.objects.filter(
        content_type__app_label='farmacia',
        codename='view_inventario_antibioticos',
    ).first()
    if grupo and permiso:
        grupo.permissions.add(permiso)


class Migration(migrations.Migration):

    dependencies = [
        ('farmacia', '0025_medico_solo_inventario_general'),
    ]

    operations = [
        migrations.RunPython(otorgar_consulta_antibioticos_a_medico, migrations.RunPython.noop),
    ]
