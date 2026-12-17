from django.db import migrations, models
import django.db.models.deletion


PERFILES_BASE = {
    'JEFE_FARMACIA': {
        'grupo': 'Jefe de Farmacia',
        'descripcion': 'Gestiona medicamentos y lotes; revisa, responde y completa colectivos.',
        'permisos': {
            'farmacia.view_medicamento', 'farmacia.add_medicamento',
            'farmacia.change_medicamento', 'farmacia.delete_medicamento',
            'farmacia.view_lote', 'farmacia.add_lote', 'farmacia.change_lote',
            'farmacia.delete_lote', 'enfermeria.view_colectivo',
            'enfermeria.respond_colectivo', 'enfermeria.complete_colectivo',
        },
    },
    'JEFE_ENFERMERIA': {
        'grupo': 'Jefe de Enfermería',
        'descripcion': 'Administra colectivos y consulta el inventario general y de antibióticos.',
        'permisos': {
            'enfermeria.view_colectivo', 'enfermeria.add_colectivo',
            'enfermeria.change_colectivo', 'enfermeria.delete_colectivo',
            'enfermeria.create_colectivo', 'farmacia.view_medicamento',
            'farmacia.view_lote',
        },
    },
    'FARMACIA': {
        'grupo': 'Farmacéutico',
        'descripcion': 'Registra entradas, salidas y medicamentos; atiende colectivos y genera reportes.',
        'permisos': {
            'farmacia.view_medicamento', 'farmacia.add_medicamento',
            'farmacia.view_lote', 'farmacia.add_entrada', 'farmacia.view_entrada',
            'farmacia.create_salida', 'farmacia.view_receta',
            'farmacia.view_reportes', 'farmacia.export_reportes',
            'enfermeria.view_colectivo', 'enfermeria.respond_colectivo',
            'enfermeria.complete_colectivo',
        },
    },
    'ENFERMERIA': {
        'grupo': 'Enfermero/a',
        'descripcion': 'Consulta inventario y crea colectivos de enfermería.',
        'permisos': {
            'enfermeria.view_colectivo', 'enfermeria.add_colectivo',
            'enfermeria.create_colectivo', 'farmacia.view_medicamento',
            'farmacia.view_lote',
        },
    },
    'MEDICO': {
        'grupo': 'Médico',
        'descripcion': 'Consulta el inventario general sin modificar operaciones.',
        'permisos': {'farmacia.view_lote'},
    },
}


def preparar_grupos_administrables(apps, schema_editor):
    Group = apps.get_model('auth', 'Group')
    Permission = apps.get_model('auth', 'Permission')
    User = apps.get_model('farmacia', 'UsuarioPersonalizado')
    Configuracion = apps.get_model('farmacia', 'ConfiguracionGrupoAcceso')

    permisos = {
        f'{permiso.content_type.app_label}.{permiso.codename}': permiso
        for permiso in Permission.objects.filter(
            content_type__app_label__in=('farmacia', 'enfermeria')
        ).select_related('content_type')
    }

    for rol, perfil in PERFILES_BASE.items():
        grupo, creado = Group.objects.get_or_create(name=perfil['grupo'])
        # Solo sembramos permisos en un grupo que no existía. Así una decisión
        # previa de TI nunca se reemplaza durante la actualización.
        if creado:
            grupo.permissions.set([
                permisos[codigo] for codigo in perfil['permisos'] if codigo in permisos
            ])
        Configuracion.objects.get_or_create(
            grupo=grupo,
            defaults={
                'tipo': 'BASE',
                'rol_base': rol,
                'descripcion': perfil['descripcion'],
                'activo': True,
            },
        )

    # Los permisos directos heredados se convierten en una excepción documentada
    # por usuario. Al terminar, los permisos efectivos solo proceden de grupos.
    for usuario in User.objects.prefetch_related('user_permissions').all():
        permisos_directos = list(usuario.user_permissions.all())
        if not permisos_directos:
            continue
        nombre = f'Excepción migrada · {usuario.username} · #{usuario.pk}'[:150]
        grupo, _ = Group.objects.get_or_create(name=nombre)
        grupo.permissions.add(*permisos_directos)
        Configuracion.objects.get_or_create(
            grupo=grupo,
            defaults={
                'tipo': 'EXCEPCION',
                'rol_base': '',
                'descripcion': (
                    'Excepción migrada desde permisos directos de '
                    f'{usuario.username}. Revisar y conservar solo si sigue justificada.'
                ),
                'activo': True,
            },
        )
        usuario.groups.add(grupo)
        usuario.user_permissions.clear()


class Migration(migrations.Migration):

    dependencies = [
        ('farmacia', '0021_trabajos_respaldo'),
    ]

    operations = [
        migrations.CreateModel(
            name='ConfiguracionGrupoAcceso',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('tipo', models.CharField(choices=[('BASE', 'Grupo base'), ('EXCEPCION', 'Grupo de excepción')], max_length=12)),
                ('rol_base', models.CharField(blank=True, choices=[('PENDIENTE', 'Sin perfil operativo'), ('JEFE_FARMACIA', 'Jefe de Farmacia'), ('JEFE_ENFERMERIA', 'Jefe de Enfermería'), ('FARMACIA', 'Farmacéutico'), ('ENFERMERIA', 'Enfermero/a'), ('MEDICO', 'Médico/a')], help_text='Solo se usa en un grupo base; identifica el puesto operativo.', max_length=20)),
                ('descripcion', models.TextField(help_text='Indique qué habilita este grupo y, para una excepción, por qué se necesita.')),
                ('vigente_hasta', models.DateField(blank=True, help_text='Opcional. Después de esta fecha el grupo no podrá asignarse a nuevos usuarios.', null=True)),
                ('activo', models.BooleanField(default=True)),
                ('creado_en', models.DateTimeField(auto_now_add=True)),
                ('actualizado_en', models.DateTimeField(auto_now=True)),
                ('grupo', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name='configuracion_acceso', to='auth.group')),
            ],
            options={
                'verbose_name': 'Configuración de grupo de acceso',
                'verbose_name_plural': 'Configuraciones de grupos de acceso',
            },
        ),
        migrations.RunPython(preparar_grupos_administrables, migrations.RunPython.noop),
    ]
