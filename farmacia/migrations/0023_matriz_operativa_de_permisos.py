from django.db import migrations


PERMISOS_PERSONALIZADOS = [
    ('view_reportes', 'Puede ver reportes y estadísticas'),
    ('export_reportes', 'Puede exportar reportes a Excel/PDF'),
    ('view_carga_masiva', 'Puede acceder a carga masiva de Excel'),
    ('upload_carga_masiva', 'Puede subir archivos de carga masiva'),
    ('view_salidas', 'Puede ver historial de salidas'),
    ('create_salida', 'Puede registrar salidas de medicamentos'),
    ('view_inventario_general', 'Puede consultar inventario general'),
    ('view_inventario_antibioticos', 'Puede consultar inventario de antibióticos'),
    ('manage_catalogos', 'Puede gestionar catálogos (presentaciones, proveedores)'),
    ('manage_cpm', 'Puede gestionar CPM de medicamentos'),
]


MATRIZ_POR_GRUPO = {
    'Jefe de Farmacia': {
        'farmacia.view_medicamento', 'farmacia.add_medicamento',
        'farmacia.change_medicamento', 'farmacia.delete_medicamento',
        'farmacia.view_inventario_general', 'farmacia.view_inventario_antibioticos',
        'farmacia.manage_lotes', 'farmacia.delete_lote',
        'farmacia.add_entrada', 'farmacia.view_entrada',
        'farmacia.create_salida', 'farmacia.view_receta',
        'farmacia.create_transferencia', 'farmacia.view_transferencia',
        'farmacia.view_carga_masiva', 'farmacia.upload_carga_masiva',
        'farmacia.view_reportes', 'farmacia.export_reportes',
        'enfermeria.view_colectivo', 'enfermeria.respond_colectivo',
        'enfermeria.complete_colectivo',
    },
    'Jefe de Enfermería': {
        'enfermeria.view_colectivo', 'enfermeria.add_colectivo',
        'enfermeria.create_colectivo', 'enfermeria.change_colectivo',
        'enfermeria.delete_colectivo',
        'farmacia.view_inventario_general', 'farmacia.view_inventario_antibioticos',
    },
    'Enfermero/a': {
        'enfermeria.view_colectivo', 'enfermeria.add_colectivo',
        'enfermeria.create_colectivo', 'enfermeria.change_colectivo',
        'farmacia.view_inventario_general', 'farmacia.view_inventario_antibioticos',
    },
    'Farmacéutico': {
        'farmacia.view_medicamento', 'farmacia.add_medicamento',
        'farmacia.change_medicamento',
        'farmacia.view_inventario_general', 'farmacia.view_inventario_antibioticos',
        'farmacia.manage_lotes',
        'farmacia.add_entrada', 'farmacia.view_entrada',
        'farmacia.create_salida', 'farmacia.view_receta',
        'farmacia.create_transferencia', 'farmacia.view_transferencia',
        'farmacia.view_reportes', 'farmacia.export_reportes',
    },
    'Médico': {
        'farmacia.view_inventario_general', 'farmacia.view_inventario_antibioticos',
    },
}


def aplicar_matriz_operativa(apps, schema_editor):
    ContentType = apps.get_model('contenttypes', 'ContentType')
    Group = apps.get_model('auth', 'Group')
    Permission = apps.get_model('auth', 'Permission')

    tipo_permisos, _ = ContentType.objects.get_or_create(
        app_label='farmacia', model='permisospersonalizados',
    )
    for codename, nombre in PERMISOS_PERSONALIZADOS:
        Permission.objects.update_or_create(
            content_type=tipo_permisos,
            codename=codename,
            defaults={'name': nombre},
        )

    permisos = {
        f'{permiso.content_type.app_label}.{permiso.codename}': permiso
        for permiso in Permission.objects.filter(
            content_type__app_label__in=('farmacia', 'enfermeria')
        ).select_related('content_type')
    }
    for nombre_grupo, codigos in MATRIZ_POR_GRUPO.items():
        grupo, _ = Group.objects.get_or_create(name=nombre_grupo)
        grupo.permissions.set([
            permisos[codigo] for codigo in codigos if codigo in permisos
        ])


class Migration(migrations.Migration):

    dependencies = [
        ('farmacia', '0022_grupos_de_acceso_administrables'),
    ]

    operations = [
        migrations.AlterModelOptions(
            name='permisospersonalizados',
            options={
                'default_permissions': (),
                'managed': False,
                'permissions': PERMISOS_PERSONALIZADOS,
                'verbose_name': 'Permiso Personalizado',
                'verbose_name_plural': 'Permisos Personalizados',
            },
        ),
        migrations.RunPython(aplicar_matriz_operativa, migrations.RunPython.noop),
    ]
