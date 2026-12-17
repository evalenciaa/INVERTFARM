from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.forms import AdminPasswordChangeForm, UserChangeForm
from django.contrib.auth.models import Group, Permission
from django import forms
from django.db.models import Q
from django.utils.html import format_html, format_html_join
from django.utils import timezone
from .models import (
    UsuarioPersonalizado, Departamento, Proveedor, Presentacion,
    Medicamento, Lote, Entrada, DetalleEntrada, Salida, Paciente,
    Receta, RecetaMedicamento, CPMMedicamento, Almacen, Institucion,
    FuenteFinanciamiento, MedicamentoNoSurtido, SalidaTransferencia,
    DetalleSalidaTransferencia, MedicamentoNoDisponibleTransferencia,
    CatalogoAntibioticosWHO, TrabajoRespaldo, ConfiguracionGrupoAcceso,
)


def _solo_equipo_ti(request):
    """El sitio administrativo completo está reservado a superusuarios de TI."""
    return bool(
        request.user.is_authenticated
        and request.user.is_active
        and request.user.is_superuser
    )


admin.site.has_permission = _solo_equipo_ti


APLICACIONES_OPERATIVAS = ('farmacia', 'enfermeria')
PERMISOS_OPERATIVOS = {
    'farmacia': {
        'view_inventario_general', 'view_inventario_antibioticos', 'manage_lotes',
        'delete_lote', 'view_medicamento', 'add_medicamento', 'change_medicamento',
        'delete_medicamento', 'add_entrada', 'view_entrada', 'create_salida',
        'view_receta', 'create_transferencia', 'view_transferencia',
        'view_reportes', 'export_reportes', 'view_carga_masiva',
        'upload_carga_masiva',
    },
    'enfermeria': {
        'view_colectivo', 'change_colectivo', 'delete_colectivo',
        'create_colectivo', 'respond_colectivo', 'complete_colectivo',
    },
}
NOMBRES_APLICACION = {
    'farmacia': 'Farmacia',
    'enfermeria': 'Enfermería',
}
NOMBRES_PERMISO = {
    ('farmacia', 'view_inventario_general'): 'Consultar inventario general',
    ('farmacia', 'view_inventario_antibioticos'): 'Consultar inventario de antibióticos',
    ('farmacia', 'manage_lotes'): 'Consultar y modificar inventario por lotes',
    ('farmacia', 'delete_lote'): 'Eliminar lotes sin existencia',
    ('farmacia', 'view_medicamento'): 'Consultar catálogo de medicamentos',
    ('farmacia', 'add_medicamento'): 'Registrar medicamentos',
    ('farmacia', 'change_medicamento'): 'Modificar medicamentos',
    ('farmacia', 'delete_medicamento'): 'Eliminar medicamentos sin existencia',
    ('farmacia', 'add_entrada'): 'Registrar entradas',
    ('farmacia', 'view_entrada'): 'Consultar entradas',
    ('farmacia', 'create_salida'): 'Registrar salidas por receta',
    ('farmacia', 'view_receta'): 'Consultar salidas por receta',
    ('farmacia', 'create_transferencia'): 'Registrar salidas por transferencia',
    ('farmacia', 'view_transferencia'): 'Consultar salidas por transferencia',
    ('farmacia', 'view_reportes'): 'Consultar reportes',
    ('farmacia', 'export_reportes'): 'Generar y descargar reportes',
    ('farmacia', 'view_carga_masiva'): 'Acceder a cargas masivas',
    ('farmacia', 'upload_carga_masiva'): 'Procesar cargas masivas',
    ('enfermeria', 'view_colectivo'): 'Consultar colectivos',
    ('enfermeria', 'create_colectivo'): 'Crear y enviar colectivos',
    ('enfermeria', 'change_colectivo'): 'Modificar colectivos',
    ('enfermeria', 'delete_colectivo'): 'Cancelar colectivos',
    ('enfermeria', 'respond_colectivo'): 'Responder colectivos desde farmacia',
    ('enfermeria', 'complete_colectivo'): 'Confirmar surtido de colectivos',
}
ACCIONES_PERMISO = {
    'add': 'Crear',
    'change': 'Modificar',
    'delete': 'Eliminar',
    'view': 'Consultar',
}


def etiqueta_permiso(permiso):
    """Nombre útil para TI; nunca expone el codename técnico como etiqueta principal."""
    aplicacion = NOMBRES_APLICACION.get(permiso.content_type.app_label, permiso.content_type.app_label)
    etiqueta_operativa = NOMBRES_PERMISO.get((permiso.content_type.app_label, permiso.codename))
    if etiqueta_operativa:
        return f'{aplicacion} — {etiqueta_operativa}'
    accion, separador, _ = permiso.codename.partition('_')
    if separador and accion in ACCIONES_PERMISO:
        recurso = permiso.content_type.model.replace('_', ' ')
        return f'{aplicacion} — {ACCIONES_PERMISO[accion]} {recurso}'
    return f'{aplicacion} — {permiso.name}'


def configuracion_grupo(grupo):
    try:
        return grupo.configuracion_acceso
    except ConfiguracionGrupoAcceso.DoesNotExist:
        return None


class SelectorGruposAcceso(forms.ModelMultipleChoiceField):
    def label_from_instance(self, grupo):
        configuracion = configuracion_grupo(grupo)
        if not configuracion:
            return f'{grupo.name} — sin clasificar (no asignable)'
        vigencia = '' if configuracion.esta_vigente else ' — no vigente'
        return (
            f'{configuracion.get_tipo_display()}: {grupo.name} '
            f'— {configuracion.descripcion}{vigencia}'
        )


class SelectorPermisosAcceso(forms.ModelMultipleChoiceField):
    def label_from_instance(self, permiso):
        return etiqueta_permiso(permiso)


class FormularioUsuarioAcceso(UserChangeForm):
    """Edición de usuarios sin exponer el hash de contraseña como un campo editable."""
    groups = SelectorGruposAcceso(
        queryset=Group.objects.none(),
        required=True,
        label='Grupos de acceso',
        help_text=(
            'Asigne un solo grupo base y, cuando exista una autorización concreta, '
            'uno o más grupos de excepción. Los permisos nunca se asignan directamente a una persona.'
        ),
    )

    class Meta:
        model = UsuarioPersonalizado
        fields = '__all__'

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['groups'].queryset = Group.objects.select_related('configuracion_acceso').order_by('name')

    def clean_groups(self):
        grupos = self.cleaned_data['groups']
        es_superusuario = self.cleaned_data.get('is_superuser', self.instance.is_superuser)
        if es_superusuario:
            return grupos

        configuraciones = list(
            ConfiguracionGrupoAcceso.objects.filter(grupo__in=grupos).select_related('grupo')
        )
        configurados = {configuracion.grupo_id for configuracion in configuraciones}
        sin_configurar = [grupo.name for grupo in grupos if grupo.pk not in configurados]
        if sin_configurar:
            raise forms.ValidationError(
                'No se pueden asignar grupos sin clasificar: ' + ', '.join(sin_configurar) + '.'
            )

        no_vigentes = [
            configuracion.grupo.name
            for configuracion in configuraciones
            if not configuracion.esta_vigente
        ]
        if no_vigentes:
            raise forms.ValidationError(
                'No se pueden asignar grupos inactivos o vencidos: ' + ', '.join(no_vigentes) + '.'
            )

        bases = [
            configuracion for configuracion in configuraciones
            if configuracion.tipo == ConfiguracionGrupoAcceso.Tipo.BASE
        ]
        if len(bases) != 1:
            raise forms.ValidationError(
                'Cada usuario operativo debe tener exactamente un grupo base. '
                'Los permisos adicionales se asignan mediante grupos de excepción.'
            )
        return grupos


class FormularioRestablecerContrasenaAdmin(AdminPasswordChangeForm):
    """Contraseña temporal que TI entrega a un usuario que perdió el acceso."""

    def __init__(self, user, *args, **kwargs):
        super().__init__(user, *args, **kwargs)
        self.fields['password1'].label = 'Contraseña temporal'
        self.fields['password1'].help_text = (
            'El usuario deberá reemplazarla al iniciar sesión.'
        )
        self.fields['password2'].label = 'Confirmar contraseña temporal'
        self.fields['password1'].required = True
        self.fields['password2'].required = True

        # Este formulario solo sirve para entregar una contraseña temporal;
        # no permite dejar la cuenta sin autenticación por contraseña.
        autenticacion = self.fields.get('usable_password')
        if autenticacion:
            autenticacion.initial = 'true'
            autenticacion.disabled = True
            autenticacion.widget = forms.HiddenInput()


class FormularioAltaUsuarioAcceso(FormularioUsuarioAcceso):
    password1 = forms.CharField(label='Contraseña temporal', widget=forms.PasswordInput)
    password2 = forms.CharField(label='Confirmar contraseña temporal', widget=forms.PasswordInput)

    class Meta(FormularioUsuarioAcceso.Meta):
        fields = '__all__'

    def clean_password2(self):
        password1 = self.cleaned_data.get('password1')
        password2 = self.cleaned_data.get('password2')
        if password1 and password2 and password1 != password2:
            raise forms.ValidationError('Las contraseñas no coinciden.')
        return password2

    def save(self, commit=True):
        usuario = super().save(commit=False)
        usuario.set_password(self.cleaned_data['password1'])
        if commit:
            usuario.save()
            self.save_m2m()
        return usuario


# ===== USUARIO PERSONALIZADO =====
@admin.register(UsuarioPersonalizado)
class UsuarioPersonalizadoAdmin(UserAdmin):
    form = FormularioUsuarioAcceso
    add_form = FormularioAltaUsuarioAcceso
    change_password_form = FormularioRestablecerContrasenaAdmin
    list_display = ('username', 'email', 'perfil_base_lista', 'grupos_excepcion_lista', 'is_active', 'is_staff')
    list_filter = ('rol', 'is_active', 'is_staff', 'departamento')
    search_fields = ('username', 'email', 'first_name', 'last_name')
    ordering = ('-date_joined',)
    filter_horizontal = ('groups',)

    fieldsets = (
        ('Cuenta', {'fields': ('username', 'password')}),
        ('Datos personales', {'fields': ('first_name', 'last_name', 'email', 'departamento', 'telefono')}),
        ('Acceso operativo', {
            'fields': ('groups', 'perfil_base', 'grupos_excepcion', 'permisos_efectivos', 'requiere_cambio_contrasena'),
            'description': (
                'Aquí queda claro qué grupo base tiene la persona, cuáles son sus excepciones y '
                'qué permisos efectivos recibe de cada grupo. No se permiten permisos directos por usuario.'
            ),
        }),
        ('Estado', {'fields': ('is_active', 'last_login', 'date_joined')}),
        ('Privilegios de TI', {
            'fields': ('is_staff', 'is_superuser'),
            'description': 'Reservados para integrantes del equipo de TI. Los usuarios operativos no usan Django Admin.',
        }),
    )

    add_fieldsets = (
        ('Cuenta temporal', {
            'fields': ('username', 'password1', 'password2'),
            'description': 'Asigna una contraseña temporal robusta. El usuario deberá reemplazarla al iniciar sesión.',
        }),
        ('Datos personales', {'fields': ('first_name', 'last_name', 'email', 'departamento', 'telefono')}),
        ('Acceso operativo', {
            'fields': ('groups',),
            'description': (
                'Seleccione un grupo base y, solo si está justificado, grupos de excepción. '
                'Al guardar se mostrará el detalle de permisos que recibe la persona.'
            ),
        }),
        ('Estado', {'fields': ('is_active',)}),
    )
    readonly_fields = (
        'last_login', 'date_joined', 'requiere_cambio_contrasena',
        'perfil_base', 'grupos_excepcion', 'permisos_efectivos',
    )

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        return qs.select_related('departamento').prefetch_related(
            'groups__configuracion_acceso', 'groups__permissions__content_type'
        )

    def save_model(self, request, obj, form, change):
        if not change and not obj.is_superuser:
            obj.requiere_cambio_contrasena = True
            obj.tokens_validos_desde = timezone.now()
            obj.rol = 'PENDIENTE'
        super().save_model(request, obj, form, change)

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        usuario = form.instance
        if usuario.is_superuser:
            return
        grupo_base = usuario.groups.filter(
            configuracion_acceso__tipo=ConfiguracionGrupoAcceso.Tipo.BASE,
        ).values_list('configuracion_acceso__rol_base', flat=True).first()
        if grupo_base and usuario.rol != grupo_base:
            usuario.rol = grupo_base
            usuario.save(update_fields=['rol'])

    def perfil_base(self, obj):
        configuracion = ConfiguracionGrupoAcceso.objects.filter(
            grupo__user=obj,
            tipo=ConfiguracionGrupoAcceso.Tipo.BASE,
        ).select_related('grupo').first()
        if not configuracion:
            return 'Sin grupo base asignado'
        return f'{configuracion.grupo.name} ({configuracion.get_rol_base_display()})'
    perfil_base.short_description = 'Grupo base asignado'

    def grupos_excepcion(self, obj):
        grupos = ConfiguracionGrupoAcceso.objects.filter(
            grupo__user=obj,
            tipo=ConfiguracionGrupoAcceso.Tipo.EXCEPCION,
        ).select_related('grupo')
        if not grupos:
            return 'Sin excepciones'
        return format_html_join(
            '<br>',
            '{} — {}{}',
            (
                (
                    configuracion.grupo.name,
                    configuracion.descripcion,
                    '' if configuracion.esta_vigente else ' (no vigente)',
                )
                for configuracion in grupos
            ),
        )
    grupos_excepcion.short_description = 'Excepciones asignadas'

    def permisos_efectivos(self, obj):
        permisos = {}
        for grupo in obj.groups.all():
            for permiso in grupo.permissions.all():
                etiqueta, fuentes = permisos.setdefault(permiso.pk, (etiqueta_permiso(permiso), []))
                fuentes.append(grupo.name)
        if not permisos:
            return 'Sin permisos operativos'
        return format_html_join(
            '<br>',
            '{} <span style="color:#666">(por: {})</span>',
            ((etiqueta, ', '.join(fuentes)) for etiqueta, fuentes in sorted(permisos.values())),
        )
    permisos_efectivos.short_description = 'Permisos efectivos y origen'

    def perfil_base_lista(self, obj):
        return self.perfil_base(obj)
    perfil_base_lista.short_description = 'Grupo base'

    def grupos_excepcion_lista(self, obj):
        excepciones = ConfiguracionGrupoAcceso.objects.filter(
            grupo__user=obj, tipo=ConfiguracionGrupoAcceso.Tipo.EXCEPCION,
        ).values_list('grupo__name', flat=True)
        return ', '.join(excepciones) or '—'
    grupos_excepcion_lista.short_description = 'Excepciones'

    def user_change_password(self, request, id, form_url=''):
        response = super().user_change_password(request, id, form_url)
        if request.method == 'POST' and response.status_code == 302:
            usuario = self.get_object(request, id)
            if usuario and not usuario.is_superuser:
                usuario.requiere_cambio_contrasena = True
                usuario.tokens_validos_desde = timezone.now()
                usuario.save(update_fields=['requiere_cambio_contrasena', 'tokens_validos_desde'])
        return response


# ===== CONFIGURACIÓN MEJORADA DE GRUPOS =====
class ConfiguracionGrupoAccesoInline(admin.StackedInline):
    model = ConfiguracionGrupoAcceso
    extra = 0
    max_num = 1
    can_delete = False
    fields = ('tipo', 'rol_base', 'descripcion', 'vigente_hasta', 'activo', 'creado_en', 'actualizado_en')
    readonly_fields = ('creado_en', 'actualizado_en')


class FormularioGrupoAcceso(forms.ModelForm):
    permissions = SelectorPermisosAcceso(
        queryset=Permission.objects.none(),
        required=False,
        label='Permisos del grupo',
        help_text='Seleccione permisos por su nombre funcional. Se aplicarán a todas las personas de este grupo.',
    )

    class Meta:
        model = Group
        fields = ('name', 'permissions')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        permisos = Permission.objects.filter(content_type__app_label__in=APLICACIONES_OPERATIVAS)
        filtro_operativo = Q()
        for aplicacion, codenames in PERMISOS_OPERATIVOS.items():
            filtro_operativo |= Q(
                content_type__app_label=aplicacion,
                codename__in=codenames,
            )
        self.fields['permissions'].queryset = permisos.filter(filtro_operativo).select_related(
            'content_type'
        ).order_by('content_type__app_label', 'codename')


class GrupoConPermisosAdmin(admin.ModelAdmin):
    """Administración de los permisos de grupos, exclusiva para TI."""
    form = FormularioGrupoAcceso
    inlines = (ConfiguracionGrupoAccesoInline,)
    list_display = ('name', 'tipo', 'rol_base', 'cantidad_permisos', 'cantidad_usuarios', 'vigencia')
    search_fields = ('name',)
    fields = ('name', 'permissions', 'usuarios_asignados', 'permisos_resumen')
    readonly_fields = ('usuarios_asignados', 'permisos_resumen')
    filter_horizontal = ('permissions',)

    def tipo(self, obj):
        configuracion = configuracion_grupo(obj)
        return configuracion.get_tipo_display() if configuracion else 'Sin clasificar'
    tipo.short_description = 'Tipo'

    def rol_base(self, obj):
        configuracion = configuracion_grupo(obj)
        return configuracion.get_rol_base_display() if configuracion and configuracion.rol_base else '—'
    rol_base.short_description = 'Puesto base'

    def vigencia(self, obj):
        configuracion = configuracion_grupo(obj)
        if not configuracion:
            return 'Sin clasificar'
        if not configuracion.esta_vigente:
            return 'No vigente'
        return f'Hasta {configuracion.vigente_hasta:%d/%m/%Y}' if configuracion.vigente_hasta else 'Vigente'
    vigencia.short_description = 'Vigencia'

    def permisos_resumen(self, obj):
        permisos = obj.permissions.select_related('content_type').order_by('content_type__app_label', 'codename')
        return format_html_join('<br>', '{}', ((etiqueta_permiso(permiso),) for permiso in permisos)) or 'Sin permisos'
    permisos_resumen.short_description = 'Permisos que recibirá el grupo'

    def usuarios_asignados(self, obj):
        usuarios = obj.user_set.order_by('username').values_list('username', flat=True)
        return ', '.join(usuarios) or 'Ninguna persona asignada'
    usuarios_asignados.short_description = 'Personas asignadas a este grupo'

    def cantidad_permisos(self, obj):
        return obj.permissions.count()
    cantidad_permisos.short_description = 'Permisos'

    def cantidad_usuarios(self, obj):
        return obj.user_set.count()
    cantidad_usuarios.short_description = 'Personas'

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        return qs.select_related('configuracion_acceso').prefetch_related('permissions__content_type', 'user_set')

# Desregistrar Group por defecto y registrar el personalizado
admin.site.unregister(Group)
admin.site.register(Group, GrupoConPermisosAdmin)


@admin.register(TrabajoRespaldo)
class TrabajoRespaldoAdmin(admin.ModelAdmin):
    """Historial técnico: se consulta, nunca se altera desde Django Admin."""
    list_display = ('tipo', 'estado', 'progreso', 'etapa', 'solicitado_por', 'creado_en', 'finalizado_en')
    list_filter = ('tipo', 'estado', 'creado_en')
    search_fields = ('identificador', 'solicitado_por', 'archivo_base_datos', 'error')
    readonly_fields = (
        'identificador', 'tipo', 'estado', 'solicitado_por', 'archivo_base_datos',
        'progreso', 'etapa', 'detalles', 'error', 'creado_en', 'iniciado_en', 'finalizado_en',
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


# ===== MODELOS DE FARMACIA =====
@admin.register(Departamento)
class DepartamentoAdmin(admin.ModelAdmin):
    list_display = ('nombre',)
    search_fields = ('nombre',)


@admin.register(Proveedor)
class ProveedorAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'rfc', 'telefono', 'email', 'activo')
    list_filter = ('activo',)
    search_fields = ('nombre', 'rfc', 'email')
    list_editable = ('activo',)


@admin.register(Presentacion)
class PresentacionAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'unidades_por_caja', 'activo')
    list_filter = ('activo',)
    search_fields = ('nombre',)
    list_editable = ('activo',)


@admin.register(Medicamento)
class MedicamentoAdmin(admin.ModelAdmin):
    list_display = ('clave', 'descripcion', 'presentacion', 'costo', 'proveedor', 'activo')
    list_filter = ('activo', 'presentacion', 'proveedor')
    search_fields = ('clave', 'descripcion', 'codigo_barras')
    list_editable = ('activo',)
    ordering = ('clave',)
    
    def get_queryset(self, request):
        qs = super().get_queryset(request)
        return qs.select_related('presentacion', 'proveedor')


@admin.register(Lote)
class LoteAdmin(admin.ModelAdmin):
    list_display = ('id', 'medicamento', 'lote_codigo', 'fecha_caducidad', 'existencia', 'costo_unitario', 'color_alerta')
    list_filter = ('fecha_caducidad', 'presentacion')
    search_fields = ('id', 'lote_codigo', 'medicamento__clave', 'medicamento__descripcion')
    readonly_fields = ('id',)
    ordering = ('-fecha_caducidad',)
    
    def color_alerta(self, obj):
        color = obj.color_alerta()
        color_map = {
            'rojo': '🔴 Caducado/Próximo',
            'amarillo': '🟡 Advertencia',
            'verde': '🟢 Normal',
            'sin-fecha': '⚪ Sin fecha'
        }
        return color_map.get(color, color)
    color_alerta.short_description = 'Estado'
    
    def get_queryset(self, request):
        qs = super().get_queryset(request)
        return qs.select_related('medicamento', 'presentacion')


class RegistroOperativoSoloLecturaAdmin(admin.ModelAdmin):
    """Impide alterar evidencias generadas por los flujos operativos."""

    def get_readonly_fields(self, request, obj=None):
        return [campo.name for campo in self.model._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Entrada)
class EntradaAdmin(RegistroOperativoSoloLecturaAdmin):
    list_display = ('folio', 'fecha', 'tipo_entrada', 'institucion', 'fuente_financiamiento', 'recibido_por')
    list_filter = ('tipo_entrada', 'fecha', 'institucion', 'fuente_financiamiento')
    search_fields = ('folio', 'contrato', 'proceso')
    ordering = ('-fecha',)
    
    def get_queryset(self, request):
        qs = super().get_queryset(request)
        return qs.select_related('almacen', 'institucion', 'fuente_financiamiento', 'recibido_por')


@admin.register(DetalleEntrada)
class DetalleEntradaAdmin(RegistroOperativoSoloLecturaAdmin):
    list_display = ('entrada', 'medicamento', 'lote', 'caducidad', 'cantidad', 'precio_unitario', 'total')
    list_filter = ('caducidad', 'presentacion')
    search_fields = ('entrada__folio', 'medicamento__clave', 'medicamento__descripcion', 'lote')
    readonly_fields = ('total',)
    
    def total(self, obj):
        return f"${obj.total:,.2f}"
    total.short_description = 'Total'
    
    def get_queryset(self, request):
        qs = super().get_queryset(request)
        return qs.select_related('entrada', 'medicamento', 'presentacion')


@admin.register(Salida)
class SalidaAdmin(admin.ModelAdmin):
    list_display = ('id', 'lote', 'cantidad', 'fecha_hora', 'dia_semana')
    list_filter = ('fecha_hora',)
    search_fields = ('lote__id', 'lote__medicamento__descripcion')
    date_hierarchy = 'fecha_hora'
    ordering = ('-fecha_hora',)
    
    def get_queryset(self, request):
        qs = super().get_queryset(request)
        return qs.select_related('lote__medicamento')


@admin.register(Paciente)
class PacienteAdmin(admin.ModelAdmin):
    list_display = ('nombre_completo', 'curp', 'fecha_nacimiento')
    search_fields = ('nombre_completo', 'curp')
    ordering = ('nombre_completo',)


@admin.register(Receta)
class RecetaAdmin(admin.ModelAdmin):
    list_display = ('id_folio', 'paciente', 'fecha_emision', 'fecha_surtido', 'estado', 'origen', 'surtido_por')
    list_filter = ('estado', 'origen', 'fecha_surtido')
    search_fields = ('id_folio', 'paciente__nombre_completo')
    date_hierarchy = 'fecha_surtido'
    ordering = ('-fecha_surtido',)
    
    def get_queryset(self, request):
        qs = super().get_queryset(request)
        return qs.select_related('paciente', 'surtido_por')


@admin.register(RecetaMedicamento)
class RecetaMedicamentoAdmin(admin.ModelAdmin):
    list_display = ('receta', 'medicamento', 'cantidad_solicitada', 'cantidad_surtida', 'precio_unitario', 'precio_total')
    list_filter = ('receta__fecha_surtido',)
    search_fields = ('receta__id_folio', 'medicamento__descripcion')
    
    def get_queryset(self, request):
        qs = super().get_queryset(request)
        return qs.select_related('receta', 'medicamento', 'lote')


@admin.register(CPMMedicamento)
class CPMMedicamentoAdmin(admin.ModelAdmin):
    list_display = ('medicamento', 'valor', 'actualizado_en', 'actualizado_por')
    search_fields = ('medicamento__clave', 'medicamento__descripcion')
    list_filter = ('actualizado_en',)
    ordering = ('-actualizado_en',)
    
    def get_queryset(self, request):
        qs = super().get_queryset(request)
        return qs.select_related('medicamento', 'actualizado_por')


@admin.register(Almacen)
class AlmacenAdmin(admin.ModelAdmin):
    list_display = ('codigo', 'nombre', 'activo')
    list_filter = ('activo',)
    search_fields = ('codigo', 'nombre')
    list_editable = ('activo',)


@admin.register(Institucion)
class InstitucionAdmin(admin.ModelAdmin):
    list_display = ('codigo', 'nombre', 'tipo', 'telefono', 'activo')
    list_filter = ('tipo', 'activo')
    search_fields = ('codigo', 'nombre')
    list_editable = ('activo',)


@admin.register(FuenteFinanciamiento)
class FuenteFinanciamientoAdmin(admin.ModelAdmin):
    list_display = ('codigo', 'nombre', 'activo')
    list_filter = ('activo',)
    search_fields = ('codigo', 'nombre')
    list_editable = ('activo',)


@admin.register(MedicamentoNoSurtido)
class MedicamentoNoSurtidoAdmin(RegistroOperativoSoloLecturaAdmin):
    list_display = ('receta', 'medicamento_descripcion', 'cantidad_solicitada', 'motivo', 'registrado_por', 'fecha_registro')
    list_filter = ('fecha_registro',)
    search_fields = ('receta__id_folio', 'medicamento_descripcion', 'motivo')
    ordering = ('-fecha_registro',)
    
    def get_queryset(self, request):
        qs = super().get_queryset(request)
        return qs.select_related('receta', 'registrado_por')


@admin.register(SalidaTransferencia)
class SalidaTransferenciaAdmin(RegistroOperativoSoloLecturaAdmin):
    list_display = ('folio', 'institucion_destino', 'fecha', 'autorizado_por')
    list_filter = ('fecha', 'institucion_destino')
    search_fields = ('folio', 'institucion_destino__nombre', 'autorizado_por__username')
    ordering = ('-fecha',)

    def get_queryset(self, request):
        return super().get_queryset(request).select_related(
            'institucion_destino', 'autorizado_por'
        )


@admin.register(DetalleSalidaTransferencia)
class DetalleSalidaTransferenciaAdmin(RegistroOperativoSoloLecturaAdmin):
    list_display = ('transferencia', 'lote', 'cantidad', 'costo_unitario', 'total')
    search_fields = (
        'transferencia__folio', 'lote__id', 'lote__medicamento__clave',
        'lote__medicamento__descripcion',
    )

    def total(self, obj):
        return f"${obj.total:,.2f}"
    total.short_description = 'Total'

    def get_queryset(self, request):
        return super().get_queryset(request).select_related(
            'transferencia__institucion_destino', 'lote__medicamento'
        )


@admin.register(MedicamentoNoDisponibleTransferencia)
class MedicamentoNoDisponibleTransferenciaAdmin(RegistroOperativoSoloLecturaAdmin):
    list_display = (
        'transferencia', 'medicamento_descripcion', 'cantidad_solicitada',
        'registrado_por', 'fecha_registro',
    )
    list_filter = ('fecha_registro',)
    search_fields = ('transferencia__folio', 'medicamento_descripcion', 'motivo')
    ordering = ('-fecha_registro',)

    def get_queryset(self, request):
        return super().get_queryset(request).select_related(
            'transferencia', 'registrado_por'
        )


@admin.register(CatalogoAntibioticosWHO)
class CatalogoAntibioticosWHOAdmin(admin.ModelAdmin):
    """Catálogo mantenible por TI para clasificar antibióticos AWaRe/ATC."""
    list_display = ('codigo_atc', 'categoria_aware', 'valor_atc', 'fuente_valor_atc')
    list_filter = ('categoria_aware', 'fuente_valor_atc')
    search_fields = ('codigo_atc',)
    ordering = ('codigo_atc',)


# ===== PERSONALIZACIÓN DEL SITIO ADMIN =====
admin.site.site_header = 'INVENTFARM - Administración'
admin.site.site_title = 'INVENTFARM Admin'
admin.site.index_title = 'Panel de Administración del Hospital'
