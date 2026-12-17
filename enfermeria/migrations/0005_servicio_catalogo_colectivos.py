# Generado para convertir el texto histórico de los colectivos en un catálogo administrable.

import django.db.models.deletion
from django.db import migrations, models


SERVICIOS_INICIALES = (
    'Urgencias',
    'Hospitalización Piso 1',
    'Hospitalización Piso 2',
    'Hospitalización Piso 3',
    'UCI Adultos',
    'UCI Pediátrica',
    'UCI Neonatal',
    'Quirófano',
    'Labor y Parto',
    'Tococirugía',
    'Sala de Choque',
    'Consulta Externa',
)


def crear_catalogo_y_conservar_historico(apps, schema_editor):
    Servicio = apps.get_model('enfermeria', 'Servicio')
    Colectivo = apps.get_model('enfermeria', 'Colectivo')

    for indice, nombre in enumerate(SERVICIOS_INICIALES, start=1):
        Servicio.objects.get_or_create(
            nombre=nombre,
            defaults={'activo': True, 'orden': indice * 10},
        )

    for colectivo in Colectivo.objects.all().iterator():
        nombre = (colectivo.servicio_historico or '').strip()
        if not nombre:
            nombre = 'Servicio no especificado'
        servicio, creado = Servicio.objects.get_or_create(
            nombre=nombre,
            defaults={
                'activo': nombre != 'Servicio no especificado',
                'orden': 999,
            },
        )
        colectivo.servicio_id = servicio.pk
        colectivo.save(update_fields=['servicio'])


def restaurar_texto_historico(apps, schema_editor):
    Colectivo = apps.get_model('enfermeria', 'Colectivo')
    for colectivo in Colectivo.objects.select_related('servicio').all().iterator():
        colectivo.servicio_historico = colectivo.servicio.nombre
        colectivo.save(update_fields=['servicio_historico'])


class Migration(migrations.Migration):

    dependencies = [
        ('enfermeria', '0004_alter_colectivo_options'),
    ]

    operations = [
        migrations.CreateModel(
            name='Servicio',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('nombre', models.CharField(max_length=100, unique=True)),
                ('activo', models.BooleanField(default=True, help_text='Solo los servicios activos aparecen al crear colectivos nuevos.')),
                ('orden', models.PositiveSmallIntegerField(default=0)),
                ('creado_en', models.DateTimeField(auto_now_add=True)),
                ('actualizado_en', models.DateTimeField(auto_now=True)),
            ],
            options={
                'ordering': ('orden', 'nombre'),
                'verbose_name': 'Servicio de Enfermería',
                'verbose_name_plural': 'Servicios de Enfermería',
            },
        ),
        migrations.RenameField(
            model_name='colectivo',
            old_name='servicio',
            new_name='servicio_historico',
        ),
        migrations.AddField(
            model_name='colectivo',
            name='servicio',
            field=models.ForeignKey(
                blank=True,
                help_text='Servicio clínico que solicita el colectivo.',
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name='colectivos',
                to='enfermeria.servicio',
            ),
        ),
        migrations.RunPython(crear_catalogo_y_conservar_historico, restaurar_texto_historico),
        migrations.AlterField(
            model_name='colectivo',
            name='servicio',
            field=models.ForeignKey(
                help_text='Servicio clínico que solicita el colectivo.',
                on_delete=django.db.models.deletion.PROTECT,
                related_name='colectivos',
                to='enfermeria.servicio',
            ),
        ),
        migrations.RemoveField(
            model_name='colectivo',
            name='servicio_historico',
        ),
    ]
