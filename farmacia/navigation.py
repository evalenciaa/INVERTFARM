"""Reglas de visibilidad de la navegación; no sustituyen las validaciones de vistas."""


PERMISOS_MODULO_FARMACIA = (
    'farmacia.add_medicamento',
    'farmacia.add_entrada',
    'farmacia.create_salida',
    'farmacia.create_transferencia',
    'farmacia.manage_lotes',
    'farmacia.view_reportes',
    'farmacia.view_carga_masiva',
    'enfermeria.respond_colectivo',
    'enfermeria.complete_colectivo',
)

PERMISOS_MODULO_ENFERMERIA = (
    'enfermeria.create_colectivo',
    'enfermeria.change_colectivo',
    'enfermeria.delete_colectivo',
)


def mostrar_indicadores_farmacia(usuario):
    """Determina si puede ver indicadores operativos exclusivos de Farmacia."""
    if not getattr(usuario, 'is_authenticated', False):
        return False
    if usuario.is_superuser:
        return True
    return getattr(usuario, 'rol', None) not in {'ENFERMERIA', 'MEDICO'}


def navegacion_usuario(usuario):
    """Devuelve exclusivamente las opciones que deben mostrarse al usuario."""
    if not getattr(usuario, 'is_authenticated', False):
        return {
            'mostrar_farmacia': False,
            'mostrar_enfermeria': False,
            'mostrar_inventario_general': False,
            'mostrar_inventario_antibioticos': False,
            'mostrar_indicadores_farmacia': False,
        }

    if usuario.is_superuser:
        return {
            'mostrar_farmacia': True,
            'mostrar_enfermeria': True,
            'mostrar_inventario_general': True,
            'mostrar_inventario_antibioticos': True,
            'mostrar_indicadores_farmacia': True,
        }

    tiene_alguno = lambda permisos: any(usuario.has_perm(permiso) for permiso in permisos)
    return {
        'mostrar_farmacia': tiene_alguno(PERMISOS_MODULO_FARMACIA),
        'mostrar_enfermeria': tiene_alguno(PERMISOS_MODULO_ENFERMERIA),
        'mostrar_inventario_general': usuario.has_perm('farmacia.view_inventario_general'),
        'mostrar_inventario_antibioticos': usuario.has_perm(
            'farmacia.view_inventario_antibioticos'
        ),
        'mostrar_indicadores_farmacia': mostrar_indicadores_farmacia(usuario),
    }
