from django.db import migrations


def eliminar_permiso_duplicado(apps, schema_editor):
    Group = apps.get_model('auth', 'Group')
    Permission = apps.get_model('auth', 'Permission')

    permiso = Permission.objects.filter(
        content_type__app_label='enfermeria',
        codename='add_colectivo',
    ).first()
    if permiso:
        for grupo in Group.objects.filter(name__in=('Jefe de Enfermería', 'Enfermero/a')):
            grupo.permissions.remove(permiso)


class Migration(migrations.Migration):

    dependencies = [
        ('farmacia', '0023_matriz_operativa_de_permisos'),
    ]

    operations = [
        migrations.RunPython(eliminar_permiso_duplicado, migrations.RunPython.noop),
    ]
