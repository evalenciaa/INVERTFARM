from django.contrib import admin
from django.db.models import Count

from .models import Colectivo, ColectivoMedicamento, Servicio


@admin.register(Servicio)
class ServicioAdmin(admin.ModelAdmin):
    """Catálogo administrable por TI para las áreas clínicas de Enfermería."""

    list_display = ('nombre', 'activo', 'orden', 'colectivos_registrados')
    list_filter = ('activo',)
    search_fields = ('nombre',)
    list_editable = ('activo', 'orden')
    ordering = ('orden', 'nombre')

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(
            total_colectivos=Count('colectivos')
        )

    def colectivos_registrados(self, obj):
        return obj.total_colectivos
    colectivos_registrados.short_description = 'Colectivos registrados'
    colectivos_registrados.admin_order_field = 'total_colectivos'

    def has_delete_permission(self, request, obj=None):
        if obj is not None and obj.colectivos.exists():
            return False
        return super().has_delete_permission(request, obj)

    def get_actions(self, request):
        acciones = super().get_actions(request)
        # La desactivación conserva el historial; los registros sin uso aún
        # pueden eliminarse desde su ficha individual.
        acciones.pop('delete_selected', None)
        return acciones


class RegistroColectivoSoloLecturaAdmin(admin.ModelAdmin):
    """Los colectivos son evidencia operativa y no se modifican desde Admin."""

    def get_readonly_fields(self, request, obj=None):
        return [campo.name for campo in self.model._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

@admin.register(Colectivo)
class ColectivoAdmin(RegistroColectivoSoloLecturaAdmin):
    list_display = (
        'folio', 
        'tipo_colectivo', 
        'paciente', 
        'servicio', 
        'estado', 
        'fecha_solicitud', 
        'enfermero_solicitante',
        'farmaceutico_asignado'
    )
    list_filter = ('tipo_colectivo', 'estado', 'servicio', 'fecha_solicitud', 'turno')
    search_fields = (
        'folio', 
        'paciente__nombre_completo', 
        'servicio', 
        'numero_cama',
        'enfermero_solicitante__username',
        'farmaceutico_asignado__username'
    )
    readonly_fields = ('folio', 'fecha_solicitud', 'fecha_respuesta_farmacia', 'fecha_completado', 'created_at', 'updated_at')
    ordering = ('-fecha_solicitud',)
    
    fieldsets = (
        ('Identificación', {
            'fields': ('folio', 'tipo_colectivo', 'estado')
        }),
        ('Información del Paciente', {
            'fields': ('paciente', 'numero_cama'),
            'description': 'Solo para colectivos de tipo PACIENTE'
        }),
        ('Información del Servicio', {
            'fields': ('servicio', 'turno'),
            'description': 'El turno solo aplica para colectivos de tipo STOCK'
        }),
        ('Responsables', {
            'fields': ('enfermero_solicitante', 'farmaceutico_asignado')
        }),
        ('Fechas', {
            'fields': ('fecha_solicitud', 'fecha_respuesta_farmacia', 'fecha_completado'),
            'classes': ('collapse',)
        }),
        ('Observaciones', {
            'fields': ('observaciones_enfermeria', 'respuesta_farmacia'),
            'classes': ('collapse',)
        }),
        ('Auditoría', {
            'fields': ('created_at', 'updated_at'),
            'classes': ('collapse',)
        }),
    )
    
    def get_queryset(self, request):
        qs = super().get_queryset(request)
        return qs.select_related('paciente', 'servicio', 'enfermero_solicitante', 'farmaceutico_asignado')
    
@admin.register(ColectivoMedicamento)
class ColectivoMedicamentoAdmin(RegistroColectivoSoloLecturaAdmin):
    list_display = (
        'colectivo', 
        'medicamento', 
        'cantidad_solicitada', 
        'cantidad_surtida', 
        'disponible',
        'porcentaje_surtido_display'
    )
    list_filter = ('disponible', 'colectivo__estado', 'colectivo__tipo_colectivo')
    search_fields = (
        'colectivo__folio', 
        'medicamento__clave', 
        'medicamento__descripcion'
    )
    readonly_fields = ('created_at', 'updated_at', 'porcentaje_surtido')
    ordering = ('-created_at',)
    
    def porcentaje_surtido_display(self, obj):
        porcentaje = obj.porcentaje_surtido()
        if porcentaje >= 100:
            emoji = '🟢'
        elif porcentaje >= 50:
            emoji = '🟡'
        else:
            emoji = '🔴'
        return f"{emoji} {porcentaje}%"
    porcentaje_surtido_display.short_description = 'Surtido'
    
    def get_queryset(self, request):
        qs = super().get_queryset(request)
        return qs.select_related('colectivo', 'medicamento')


# ===== PERSONALIZACIÓN DEL SITIO ADMIN =====
admin.site.site_header = 'INVENTFARM - Administración'
admin.site.site_title = 'INVENTFARM Admin'
admin.site.index_title = 'Panel de Administración del Hospital'
