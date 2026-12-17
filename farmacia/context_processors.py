from .navigation import navegacion_usuario


def navegacion_visible(request):
    """Hace disponibles las reglas de navegación para todos los templates."""
    return {'ui': navegacion_usuario(request.user)}
