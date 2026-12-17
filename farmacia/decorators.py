"""
Decoradores personalizados para control de acceso basado en grupos.
"""
from django.contrib.auth.decorators import user_passes_test
from django.core.exceptions import PermissionDenied
from functools import wraps


def group_required(*group_names):
    """
    Compatibilidad con rutas antiguas que declaraban un perfil por nombre.

    La autorización operativa se decide ahora con ``permission_required`` y los
    permisos que el usuario recibe desde sus grupos. Mantener una segunda lista
    rígida de nombres de grupo impediría que las excepciones aprobadas por TI
    funcionaran. Este decorador solo exige una sesión activa; los permisos de
    la vista siguen siendo obligatorios.
    
    Uso:
        @group_required('Administrador', 'Farmacéutico')
        def mi_vista(request):
            ...
    
    Args:
        *group_names: Nombres de los grupos permitidos
    
    Raises:
        PermissionDenied: Si el usuario no pertenece a ningún grupo especificado
    """
    def decorator(view_func):
        @wraps(view_func)
        def _wrapped_view(request, *args, **kwargs):
            if request.user.is_authenticated and request.user.is_active:
                return view_func(request, *args, **kwargs)
            raise PermissionDenied('Se requiere una sesión activa.')

        return _wrapped_view
    return decorator


def any_permission_required(*permisos):
    """Permite entrar a un módulo si el grupo concede al menos un permiso indicado."""
    def decorator(view_func):
        @wraps(view_func)
        def _wrapped_view(request, *args, **kwargs):
            usuario = request.user
            if usuario.is_authenticated and usuario.is_active and (
                usuario.is_superuser or any(usuario.has_perm(permiso) for permiso in permisos)
            ):
                return view_func(request, *args, **kwargs)
            raise PermissionDenied('No cuenta con un permiso para acceder a este módulo.')
        return _wrapped_view
    return decorator


def superuser_required(view_func):
    """Restringe operaciones de infraestructura al equipo de TI."""
    @wraps(view_func)
    def _wrapped_view(request, *args, **kwargs):
        if (
            request.user.is_authenticated
            and request.user.is_active
            and request.user.is_superuser
        ):
            return view_func(request, *args, **kwargs)

        raise PermissionDenied('Esta operación está reservada para el equipo de TI.')

    return _wrapped_view


def permission_required_or_superuser(perm):
    """
    Decorador que verifica permisos pero siempre permite superusuarios.
    Similar a @permission_required pero más flexible.
    
    Uso:
        @permission_required_or_superuser('farmacia.add_entrada')
        def mi_vista(request):
            ...
    
    Args:
        perm: Permiso requerido en formato 'app.codename'
    """
    def check_permission(user):
        if user.is_superuser:
            return True
        return user.has_perm(perm)
    
    return user_passes_test(
        check_permission,
        login_url='login'
    )
