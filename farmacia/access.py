"""Catálogo inicial de perfiles operativos y utilidades de compatibilidad.

Los permisos se administran desde grupos en Django Admin. Este catálogo solo
sirve para inicializar los grupos canónicos y para reconocer instalaciones que
aún usan los nombres históricos; no debe sobrescribir ajustes realizados por TI.
"""
from django.contrib.auth.models import Group


PERFILES = {
    'JEFE_FARMACIA': {
        'grupo': 'Jefe de Farmacia',
        'descripcion': (
            'Gestiona medicamentos y lotes; revisa, responde y completa colectivos. '
            'No administra usuarios, respaldos ni Django Admin.'
        ),
        'permisos': {
            'farmacia.view_medicamento', 'farmacia.add_medicamento',
            'farmacia.change_medicamento', 'farmacia.delete_medicamento',
            'farmacia.view_inventario_general', 'farmacia.view_inventario_antibioticos',
            'farmacia.manage_lotes', 'farmacia.delete_lote',
            'farmacia.add_entrada', 'farmacia.view_entrada',
            'farmacia.create_salida', 'farmacia.view_receta',
            'farmacia.create_transferencia', 'farmacia.view_transferencia',
            'farmacia.view_carga_masiva', 'farmacia.upload_carga_masiva',
            'farmacia.view_reportes', 'farmacia.export_reportes',
            'enfermeria.view_colectivo',
            'enfermeria.respond_colectivo', 'enfermeria.complete_colectivo',
        },
    },
    'JEFE_ENFERMERIA': {
        'grupo': 'Jefe de Enfermería',
        'descripcion': (
            'Administra colectivos de enfermería y consulta inventario general y de '
            'antibióticos. No modifica operaciones de farmacia.'
        ),
        'permisos': {
            'enfermeria.view_colectivo',
            'enfermeria.change_colectivo', 'enfermeria.delete_colectivo',
            'enfermeria.create_colectivo',
            'farmacia.view_inventario_general', 'farmacia.view_inventario_antibioticos',
        },
    },
    'FARMACIA': {
        'grupo': 'Farmacéutico',
        'descripcion': (
            'Registra entradas, salidas y medicamentos; consulta y modifica inventario, '
            'y genera reportes. No elimina inventario ni hace cargas masivas.'
        ),
        'permisos': {
            'farmacia.view_medicamento', 'farmacia.add_medicamento',
            'farmacia.change_medicamento',
            'farmacia.view_inventario_general', 'farmacia.view_inventario_antibioticos',
            'farmacia.manage_lotes',
            'farmacia.add_entrada', 'farmacia.view_entrada',
            'farmacia.create_salida', 'farmacia.view_receta',
            'farmacia.create_transferencia', 'farmacia.view_transferencia',
            'farmacia.view_reportes', 'farmacia.export_reportes',
        },
    },
    'ENFERMERIA': {
        'grupo': 'Enfermero/a',
        'descripcion': (
            'Consulta inventario general y de antibióticos; crea colectivos y descarga '
            'sus propios reportes. Puede crear y modificar colectivos, pero no cancelarlos.'
        ),
        'permisos': {
            'enfermeria.view_colectivo',
            'enfermeria.change_colectivo', 'enfermeria.create_colectivo',
            'farmacia.view_inventario_general', 'farmacia.view_inventario_antibioticos',
        },
    },
    'MEDICO': {
        'grupo': 'Médico',
        'descripcion': (
            'Consulta el inventario general y el de antibióticos. No puede modificar '
            'ni exportar información, ni acceder a otros módulos operativos.'
        ),
        'permisos': {
            'farmacia.view_inventario_general',
            'farmacia.view_inventario_antibioticos',
        },
    },
}


def sincronizar_perfil(usuario):
    """Compatibilidad con altas antiguas, sin borrar ajustes de TI.

    Antes esta función eliminaba todos los grupos y permisos directos del
    usuario. Ahora únicamente agrega su grupo base canónico si todavía no lo
    tiene. Las excepciones existentes y los permisos configurados en el grupo
    quedan intactos.
    """
    if usuario.is_superuser:
        return None

    configuracion = PERFILES.get(usuario.rol)
    if not configuracion:
        return None

    grupo, _ = Group.objects.get_or_create(name=configuracion['grupo'])
    usuario.groups.add(grupo)
    return grupo


def descripcion_perfil(rol):
    configuracion = PERFILES.get(rol)
    return configuracion['descripcion'] if configuracion else 'Sin perfil operativo asignado.'
