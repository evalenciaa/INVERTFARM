from django.db import models
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver
from datetime import date, timedelta
from django.contrib.auth.models import AbstractUser, Group
from django.contrib.auth.hashers import check_password
from django.core.mail import send_mail
from django.conf import settings
from django.utils.timezone import now
from datetime import date
from django.utils import timezone
from django.db import transaction
import uuid
import html
import logging
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.core.mail import send_mail, EmailMultiAlternatives
from django.template.loader import render_to_string

logger = logging.getLogger(__name__)


class Departamento(models.Model):
    nombre = models.CharField(max_length=100, unique=True)
    
    def __str__(self):
        return self.nombre


class TrabajoRespaldo(models.Model):
    """Solicitud durable de copia o restauración procesada fuera de la web."""

    class Tipo(models.TextChoices):
        CREAR = 'CREAR', 'Crear copia'
        RESTAURAR = 'RESTAURAR', 'Restaurar copia'

    class Estado(models.TextChoices):
        PENDIENTE = 'PENDIENTE', 'En espera'
        EJECUTANDO = 'EJECUTANDO', 'En ejecución'
        COMPLETADO = 'COMPLETADO', 'Completado'
        ERROR = 'ERROR', 'Error'

    identificador = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    tipo = models.CharField(max_length=12, choices=Tipo.choices)
    estado = models.CharField(max_length=12, choices=Estado.choices, default=Estado.PENDIENTE)
    solicitado_por = models.CharField(max_length=150, blank=True)
    archivo_base_datos = models.CharField(max_length=255, blank=True)
    progreso = models.PositiveSmallIntegerField(default=0)
    etapa = models.CharField(max_length=160, default='En espera')
    detalles = models.JSONField(default=dict, blank=True)
    error = models.TextField(blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)
    iniciado_en = models.DateTimeField(null=True, blank=True)
    finalizado_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = 'Trabajo de respaldo'
        verbose_name_plural = 'Trabajos de respaldo'
        ordering = ('-creado_en',)
        indexes = [
            models.Index(fields=('estado', 'creado_en'), name='trab_respaldo_estado_fecha_idx'),
            models.Index(fields=('tipo', 'estado'), name='trab_respaldo_tipo_estado_idx'),
        ]

    def __str__(self):
        return f'{self.get_tipo_display()} · {self.get_estado_display()} · {self.creado_en:%d/%m/%Y %H:%M}'


class ControlRespaldo(models.Model):
    """Fila centinela para serializar la cola en MySQL entre procesos."""
    clave = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)

    class Meta:
        verbose_name = 'Control interno de respaldos'
        verbose_name_plural = 'Control interno de respaldos'


class UsuarioPersonalizado(AbstractUser):
    ROLES = (
        ('PENDIENTE', 'Sin perfil operativo'),
        ('JEFE_FARMACIA', 'Jefe de Farmacia'),
        ('JEFE_ENFERMERIA', 'Jefe de Enfermería'),
        ('FARMACIA', 'Farmacéutico'),
        ('ENFERMERIA', 'Enfermero/a'),
        ('MEDICO', 'Médico/a'),
    )
    rol = models.CharField(max_length=20, choices=ROLES)
    departamento = models.ForeignKey(Departamento, on_delete=models.SET_NULL, null=True, blank=True)
    telefono = models.CharField(max_length=15, blank=True)
    requiere_cambio_contrasena = models.BooleanField(default=False)
    tokens_validos_desde = models.DateTimeField(null=True, blank=True)
    
    class Meta:
        verbose_name = 'Usuario'
        verbose_name_plural = 'Usuarios'
        # ✅ PERMISOS PERSONALIZADOS
        permissions = [
            ('view_inventory_readonly', 'Puede ver inventario (solo lectura)'),
            ('manage_pharmacy', 'Puede administrar farmacia completa'),
            ('manage_nursing', 'Puede administrar enfermería completa'),
        ]
    
    def __str__(self):
        return f"{self.username} ({self.get_rol_display()})"
    
    def check_password(self, raw_password):
        if self.is_superuser:
            return super().check_password(raw_password)
        return super().check_password(raw_password)
    
    def get_rol_display(self):
        """
        Retorna el perfil operativo definido para el usuario.
        """
        if self.is_superuser:
            return 'Superusuario / TI'
        return dict(self.ROLES).get(self.rol, 'Sin perfil asignado')
    
    def get_rol_icono(self):
        """
        Retorna el ícono FontAwesome según el rol.
        """
        if self.is_superuser:
            return 'fa-user-shield'
        
        grupos = self.groups.values_list('name', flat=True)
        
        if 'Jefe de Farmacia' in grupos:
            return 'fa-user-tie'
        elif 'Farmacéutico' in grupos or 'Jefe farmacia' in grupos:
            return 'fa-pills'
        elif 'Jefe de Enfermería' in grupos or 'Jefe enfermeros' in grupos:
            return 'fa-user-nurse'
        elif 'Enfermero/a' in grupos:
            return 'fa-user-nurse'
        elif 'Médico' in grupos:
            return 'fa-user-md'
        
        return 'fa-user'


class ConfiguracionGrupoAcceso(models.Model):
    """Describe el propósito operativo de un grupo de permisos.

    Los permisos siempre viven en ``auth.Group``. Este modelo únicamente hace
    explícito para TI si se trata del grupo base de un puesto o de una excepción
    documentada, para que las asignaciones sean auditables y comprensibles.
    """

    class Tipo(models.TextChoices):
        BASE = 'BASE', 'Grupo base'
        EXCEPCION = 'EXCEPCION', 'Grupo de excepción'

    grupo = models.OneToOneField(
        Group,
        on_delete=models.CASCADE,
        related_name='configuracion_acceso',
    )
    tipo = models.CharField(max_length=12, choices=Tipo.choices)
    rol_base = models.CharField(
        max_length=20,
        choices=UsuarioPersonalizado.ROLES,
        blank=True,
        help_text='Solo se usa en un grupo base; identifica el puesto operativo.',
    )
    descripcion = models.TextField(
        help_text='Indique qué habilita este grupo y, para una excepción, por qué se necesita.'
    )
    vigente_hasta = models.DateField(
        null=True,
        blank=True,
        help_text='Opcional. Después de esta fecha el grupo no podrá asignarse a nuevos usuarios.',
    )
    activo = models.BooleanField(default=True)
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Configuración de grupo de acceso'
        verbose_name_plural = 'Configuraciones de grupos de acceso'

    def __str__(self):
        return f'{self.get_tipo_display()} · {self.grupo.name}'

    @property
    def esta_vigente(self):
        return self.activo and (
            self.vigente_hasta is None or self.vigente_hasta >= timezone.localdate()
        )

    def clean(self):
        super().clean()
        if self.tipo == self.Tipo.BASE:
            if self.rol_base in ('', 'PENDIENTE'):
                raise ValidationError({'rol_base': 'Un grupo base debe indicar el puesto operativo.'})
            if ConfiguracionGrupoAcceso.objects.exclude(pk=self.pk).filter(
                tipo=self.Tipo.BASE,
                rol_base=self.rol_base,
            ).exists():
                raise ValidationError({'rol_base': 'Ya existe un grupo base para este puesto operativo.'})
        elif self.rol_base:
            raise ValidationError({'rol_base': 'Los grupos de excepción no se vinculan a un puesto base.'})


class PerfilUsuario(models.Model):
    user = models.OneToOneField(UsuarioPersonalizado, on_delete=models.CASCADE)
    departamento = models.ForeignKey(Departamento, on_delete=models.SET_NULL, null=True, blank=True)

    def __str__(self):
        return f"{self.user.username} - {self.departamento}"
    

# ===== MODELO PARA PERMISOS PERSONALIZADOS =====
class PermisosPersonalizados(models.Model):
    """
    Modelo ficticio solo para definir permisos personalizados del sistema.
    No se crea tabla en la base de datos (managed=False).
    Los permisos se almacenan en la tabla auth_permission de Django.
    """
    
    class Meta:
        managed = False  # No crear tabla en BD
        default_permissions = ()  # No crear permisos automáticos (add, change, delete, view)
        verbose_name = 'Permiso Personalizado'
        verbose_name_plural = 'Permisos Personalizados'
        
        permissions = [
            # PERMISOS DE REPORTES
            ("view_reportes", "Puede ver reportes y estadísticas"),
            ("export_reportes", "Puede exportar reportes a Excel/PDF"),
            
            # PERMISOS DE CARGA MASIVA
            ("view_carga_masiva", "Puede acceder a carga masiva de Excel"),
            ("upload_carga_masiva", "Puede subir archivos de carga masiva"),
            
            # PERMISOS DE SALIDAS
            ("view_salidas", "Puede ver historial de salidas"),
            ("create_salida", "Puede registrar salidas de medicamentos"),
            
            # PERMISOS DE INVENTARIO (adicionales)
            ("view_inventario_general", "Puede consultar inventario general"),
            ("view_inventario_antibioticos", "Puede consultar inventario de antibióticos"),
            
            # PERMISOS DE GESTIÓN
            ("manage_catalogos", "Puede gestionar catálogos (presentaciones, proveedores)"),
            ("manage_cpm", "Puede gestionar CPM de medicamentos"),
        ]


class FolioConsecutivo(models.Model):
    tipo = models.CharField(max_length=10)
    fecha = models.DateField()
    ultimo_numero = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['tipo', 'fecha'],
                name='folio_consecutivo_tipo_fecha_unico',
            ),
        ]

    def __str__(self):
        return f'{self.tipo}-{self.fecha:%Y%m%d}: {self.ultimo_numero}'


class Proveedor(models.Model):
    nombre = models.CharField(max_length=100, verbose_name="Nombre del Proveedor")
    rfc = models.CharField(max_length=13, blank=True, null=True, verbose_name="RFC")
    direccion = models.TextField(blank=True, null=True, verbose_name="Dirección")
    telefono = models.CharField(max_length=15, blank=True, null=True, verbose_name="Teléfono")
    email = models.EmailField(blank=True, null=True, verbose_name="Correo Electrónico")
    activo = models.BooleanField(default=True, verbose_name="¿Activo?")
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Proveedor"
        verbose_name_plural = "Proveedores"
        ordering = ['nombre']

    def __str__(self):
        return self.nombre

class Presentacion(models.Model):
    nombre = models.CharField(max_length=20, unique=True)  # 'CAJA', 'UNIDAD'
    unidades_por_caja = models.IntegerField(default=1, help_text="Solo aplica si es caja")
    activo = models.BooleanField(default=True)

    def __str__(self):
        n = (self.nombre or "").strip().upper()

        # Solo estas presentaciones usan unidades por caja (ajusta si aplica a más)
        if n in ("CAJA", "AMPOLLETA"):
            return f"{n} ({self.unidades_por_caja} unidades)"

        # Para POLVO, SOLUCION, etc. muestra el nombre tal cual
        return self.nombre


    def delete(self, *args, **kwargs):
        """Sobrescribimos delete para desactivar en lugar de borrar"""
        self.activo = False
        self.save()


class Medicamento(models.Model):
    id = models.BigAutoField(primary_key=True)
    clave = models.CharField(max_length=50, unique=True)
    descripcion = models.TextField(verbose_name="Descripción", blank=False)
    codigo_barras = models.CharField(max_length=40, null=True, blank=True)
    costo = models.DecimalField(max_digits=10, decimal_places=2, verbose_name="Costo Unitario", default=0.00)
    proveedor = models.ForeignKey(Proveedor, on_delete=models.SET_NULL, null=True, blank=True, verbose_name="Proveedor")
    presentacion = models.ForeignKey(Presentacion, on_delete=models.SET_NULL, null=True, blank=True, verbose_name="Presentación")
    activo = models.BooleanField(default=True)
    es_antibiotico = models.BooleanField(default=False)
    via_administracion = models.CharField(max_length=20, blank=True, null=True,
        choices=[
            ('ORAL', 'Oral'),
            ('INTRAMUSCULAR', 'Intramuscular'),
            ('INTRAVENOSA', 'Intravenosa'),
        ]
    )
    codigo_atc = models.CharField(max_length=20, blank=True, null=True, db_index=True)
    categoria_aware = models.CharField(max_length=10, blank=True, null=True,
        choices=[
            ('Access', 'Access'),
            ('Watch', 'Watch'),
            ('Reserve', 'Reserve'),
        ]
    )
    gramos_por_pieza = models.DecimalField(max_digits=10, decimal_places=4, blank=True, null=True)
    valor_atc = models.DecimalField(max_digits=10, decimal_places=4, blank=True, null=True)

    def __str__(self):
        return f"{self.clave} - {self.descripcion}"
    
    class Meta:
        verbose_name = 'Medicamento'
        verbose_name_plural = 'Medicamentos'
        permissions = [
            ('view_medicamento_readonly', 'Puede ver medicamentos (solo lectura)'),
        ]

    

class CPM(models.Model):
    medicamento = models.ForeignKey(Medicamento, on_delete=models.CASCADE)
    presentacion = models.ForeignKey(Presentacion, on_delete=models.CASCADE)
    valor = models.IntegerField(default=0)  # Consumo promedio mensual en unidades

    class Meta:
        unique_together = ('medicamento', 'presentacion')

    def __str__(self):
        return f"{self.medicamento.descripcion} - {self.presentacion}: {self.valor}"


# En models.py - Agregar este modelo
class CPMMedicamento(models.Model):
    medicamento = models.OneToOneField(
        Medicamento, 
        on_delete=models.CASCADE,
        related_name='cpm_medicamento'
    )
    valor = models.PositiveIntegerField(
        default=0, 
        verbose_name="Consumo Promedio Mensual (CPM)"
    )
    actualizado_en = models.DateTimeField(auto_now=True)
    actualizado_por = models.ForeignKey(
        UsuarioPersonalizado, 
        on_delete=models.SET_NULL, 
        null=True,
        blank=True
    )

    class Meta:
        verbose_name = "CPM por Medicamento"
        verbose_name_plural = "CPMs por Medicamento"

    def __str__(self):
        return f"{self.medicamento.clave} - CPM: {self.valor}"


class Lote(models.Model):
    id = models.CharField(primary_key=True, max_length=15)
    medicamento = models.ForeignKey(Medicamento, on_delete=models.CASCADE)
    lote_codigo = models.CharField(max_length=50, null=True, blank=True)
    fecha_caducidad = models.DateField(null=False)
    existencia = models.IntegerField(default=0)
    alerta_stock_enviada = models.BooleanField(default=False)
    presentacion = models.ForeignKey(Presentacion, on_delete=models.CASCADE, null=True, blank=True)
    cpm = models.PositiveIntegerField(default=0, verbose_name="Consumo Promedio Mensual")
    costo_unitario = models.DecimalField(max_digits=10, decimal_places=2, default=0.00, validators=[MinValueValidator(0)], verbose_name="Costo unitario (lote)")
    origen = models.CharField(max_length=100, blank=True, null=True, verbose_name="Tipo de entrada")
    contrato = models.CharField(max_length=50, blank=True, null=True, verbose_name="Número de contrato")
    fuente_financiamiento = models.CharField(max_length=100, null=True, blank=True,verbose_name="Fuente de Financiamiento")


    def __str__(self):
        return f"Lote {self.id} ({self.medicamento.descripcion})"
    
    def color_alerta(self):
        if not self.fecha_caducidad:  # Manejar caso cuando fecha_caducidad es None
            return 'sin-fecha'
        
        hoy = date.today()
        if self.fecha_caducidad <= hoy + timedelta(days=180):
            return 'rojo'
        elif self.fecha_caducidad <= hoy + timedelta(days=365):
            return 'amarillo'
        else:
            return 'verde'
    
    def alerta_existencia(self):
        return self.existencia < 10
    
    def clean(self):
        if self.existencia < 0:
            raise ValidationError("La existencia no puede ser negativa")
        if self.fecha_caducidad < date.today():
            raise ValidationError("La fecha de caducidad debe ser futura")
    
    @classmethod
    def actualizar_inventario(cls, medicamento_id, lote_codigo, cantidad, fecha_caducidad, presentacion_id, costo_unitario=None):
        with transaction.atomic():
            defaults = {
                'fecha_caducidad': fecha_caducidad,
                'existencia': cantidad,
                'presentacion_id': presentacion_id,
                'id': f"LOT-{uuid.uuid4().hex[:10].upper()}",
            }
            if costo_unitario is not None:
                defaults['costo_unitario'] = costo_unitario

            lote = cls.objects.select_for_update().filter(
                lote_codigo=lote_codigo,
                medicamento_id=medicamento_id,
            ).first()
            created = lote is None

            if created:
                lote = cls.objects.create(
                    lote_codigo=lote_codigo,
                    medicamento_id=medicamento_id,
                    **defaults,
                )

            if not created:
                lote.existencia += cantidad
                if costo_unitario is not None:
                    lote.costo_unitario = costo_unitario
                lote.save()

            return lote
    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['medicamento', 'lote_codigo'],
                name='unique_medicamento_lote'
            ),
            models.CheckConstraint(
                condition=models.Q(existencia__gte=0),
                name='lote_existencia_no_negativa'
            ),
        ]
        permissions = [
            ('manage_lotes', 'Puede administrar lotes'),
        ]


class Paciente(models.Model):
    id = models.AutoField(primary_key=True)
    nombre_completo = models.CharField(max_length=200)
    curp = models.CharField(max_length=18, unique=True, blank=True, null=True)
    fecha_nacimiento = models.DateField(null=True, blank=True)

    def __str__(self):
        return self.nombre_completo


class Receta(models.Model):
    ESTADO_CHOICES = [
        ('completa', 'Completa'),
        ('parcial', 'Parcial'),
        ('no_surtida', 'No Surtida'),
    ]

    ORIGEN_CHOICES = [
        ('urgencias', 'Urgencias'),
        ('labor', 'Labor'),
        ('expulsion', 'Expulsión'),
        ('tococirugia', 'Tococirugía'),
        ('hospitalizacion_pediatria', 'Hospitalización Pediatría'),
        ('hospitalizacion_adultos', 'Hospitalización Adultos'),
        ('consulta_externa', 'Consulta Externa'),
        ('quirofano', 'Quirófano'),
        ('sala_de_choque', 'Sala de Choque'),
        ('cuidados_intensivos', 'Cuidados Intensivos'),
        ('uci_neonatal', 'UCI Neonatal'),
        ('uci_adultos', 'UCI Adultos'),
        ('ucip', 'UCI Pediátrica'),
    ]

    id_folio = models.CharField(max_length=20, unique=True)
    paciente = models.ForeignKey(Paciente, on_delete=models.CASCADE)
    fecha_emision = models.DateField()
    fecha_surtido = models.DateField(null=True, blank=True)
    estado = models.CharField(max_length=20, choices=ESTADO_CHOICES)
    origen = models.CharField(max_length=50, choices=ORIGEN_CHOICES)
    surtido_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="recetas_surtidas"
    )
    observaciones_faltantes = models.TextField(blank=True, null=True, verbose_name='Medicamentos No Surtidos', help_text='Registro de medicamentos que no pudieron ser surtidos y el motivo'
    )

    def __str__(self):
        return f"Receta {self.id_folio} - {self.paciente.nombre_completo}"
    
    class Meta:
        verbose_name = 'Receta'
        verbose_name_plural = 'Recetas'
        permissions = [
            ('process_receta', 'Puede procesar recetas'),
            ('view_receta_readonly', 'Puede ver recetas (solo lectura)'),
        ]
    

class RecetaMedicamento(models.Model):
    receta = models.ForeignKey(Receta, on_delete=models.CASCADE)
    medicamento = models.ForeignKey(Medicamento, on_delete=models.CASCADE)
    lote = models.ForeignKey(
        Lote, 
        on_delete=models.SET_NULL, 
        null=True, 
        blank=True
    )
    cantidad_solicitada = models.IntegerField()
    cantidad_surtida = models.IntegerField()
    precio_unitario = models.DecimalField(max_digits=10, decimal_places=2, default=0.00)
    precio_total = models.DecimalField(max_digits=12, decimal_places=2, default=0.00)

    def __str__(self):
        return f"{self.medicamento.descripcion} - Receta {self.receta.id_folio}"
    
    
class MedicamentoNoSurtido(models.Model):
    """Registro de medicamentos que no pudieron ser surtidos"""
    receta = models.ForeignKey(
        Receta,
        on_delete=models.CASCADE,
        related_name='medicamentos_no_surtidos'
    )
    medicamento_descripcion = models.CharField(
        max_length=200,
        verbose_name='Descripción del Medicamento'
    )
    cantidad_solicitada = models.IntegerField(
        verbose_name='Cantidad Solicitada'
    )
    motivo = models.TextField(
        verbose_name='Motivo de No Surtido'
    )
    registrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True
    )
    fecha_registro = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        verbose_name = 'Medicamento No Surtido'
        verbose_name_plural = 'Medicamentos No Surtidos'
        ordering = ['-fecha_registro']
    
    def __str__(self):
        return f"{self.medicamento_descripcion} - Receta {self.receta.id_folio}"


class Almacen(models.Model):
    codigo = models.CharField(max_length=20, unique=True, verbose_name="Código")
    nombre = models.CharField(max_length=100, verbose_name="Nombre del Almacén")
    direccion = models.TextField(verbose_name="Dirección")
    activo = models.BooleanField(default=True, verbose_name="¿Activo?")
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Almacén"
        verbose_name_plural = "Almacenes"
        ordering = ['nombre']

    def __str__(self):
        return f"{self.codigo} - {self.nombre}"

    def delete(self, *args, **kwargs):
        """Borrado lógico"""
        self.activo = False
        self.save()

class Institucion(models.Model):
    TIPOS_INSTITUCION = [
        ('HOSPITAL', 'Hospital'),
        ('CENTRO_SALUD', 'Centro de Salud'),
        ('FARMACIA', 'Farmacia'),
        ('LABORATORIO', 'Laboratorio'),
        ('OTRO', 'Otro'),
    ]
    
    codigo = models.CharField(max_length=20, unique=True, verbose_name="Código")
    nombre = models.CharField(max_length=100, verbose_name="Nombre")
    tipo = models.CharField(max_length=20, choices=TIPOS_INSTITUCION, verbose_name="Tipo")
    direccion = models.TextField(blank=True, null=True, verbose_name="Dirección")
    telefono = models.CharField(max_length=15, blank=True, null=True, verbose_name="Teléfono")
    activo = models.BooleanField(default=True, verbose_name="¿Activo?")
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Institución"
        verbose_name_plural = "Instituciones"
        ordering = ['nombre']

    def __str__(self):
        return f"{self.codigo} - {self.nombre}"

class SalidaTransferencia(models.Model):
    folio = models.CharField(max_length=20, unique=True)
    institucion_destino = models.ForeignKey(Institucion, on_delete=models.PROTECT, related_name='transferencias_recibidas', verbose_name="Institución Destino")
    fecha = models.DateTimeField(auto_now_add=True)
    autorizado_por = models.ForeignKey(UsuarioPersonalizado, on_delete=models.SET_NULL, null=True, related_name='transferencias_autorizadas')
    observaciones = models.TextField(blank=True, null=True)

    class Meta:
        verbose_name = "Salida por Transferencia"
        verbose_name_plural = "Salidas por Transferencia"
        ordering = ['-fecha']
        permissions = [
            ('create_transferencia', 'Puede registrar salidas por transferencia'),
            ('view_transferencia', 'Puede ver historial de transferencias'),
        ]

    def __str__(self):
        return f"{self.folio} → {self.institucion_destino.nombre}"


class DetalleSalidaTransferencia(models.Model):
    transferencia = models.ForeignKey(
        SalidaTransferencia, on_delete=models.CASCADE, related_name='detalles'
    )
    lote = models.ForeignKey(Lote, on_delete=models.PROTECT)
    cantidad = models.PositiveIntegerField()
    costo_unitario = models.DecimalField(max_digits=10, decimal_places=2, default=0.00)

    @property
    def total(self):
        return self.cantidad * self.costo_unitario

    def __str__(self):
        return f"{self.lote.medicamento.descripcion} x{self.cantidad}"

class FuenteFinanciamiento(models.Model):
    codigo = models.CharField(max_length=20, unique=True, verbose_name="Código")
    nombre = models.CharField(max_length=100, verbose_name="Nombre")
    descripcion = models.TextField(blank=True, verbose_name="Descripción")
    activo = models.BooleanField(default=True, verbose_name="¿Activo?")
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Fuente de Financiamiento"
        verbose_name_plural = "Fuentes de Financiamiento"
        ordering = ['nombre']

    def __str__(self):
        return f"{self.codigo} - {self.nombre}"


class Entrada(models.Model):
    TIPO_ENTRADA = [
        ('ALMACEN', 'Entrada por Almacén'),
        ('TRANSFERENCIA', 'Entrada por Transferencia'),
    ]
    
    folio = models.CharField(max_length=50, verbose_name="Folio", blank=True, null=True, unique=True, help_text="Dejar vacío para generación automática")
    fecha = models.DateTimeField(default=timezone.now, verbose_name="Fecha de Entrada")
    tipo_entrada = models.CharField(max_length=20, choices=TIPO_ENTRADA, verbose_name="Tipo de Entrada")
    almacen = models.ForeignKey(Almacen, on_delete=models.PROTECT, null=True, blank=True)
    institucion = models.ForeignKey(Institucion, on_delete=models.PROTECT, null=True, blank=True)
    fuente_financiamiento = models.ForeignKey(FuenteFinanciamiento, on_delete=models.PROTECT, null=True, blank=True, verbose_name="Fuente de Financiamiento")
    contrato = models.CharField(max_length=50, verbose_name="Número de Contrato", blank=True, null=True)
    proceso = models.CharField(max_length=100, verbose_name="Proceso")
    recibido_por = models.ForeignKey(UsuarioPersonalizado, on_delete=models.PROTECT, verbose_name="Recibido por")
    observaciones = models.TextField(blank=True, verbose_name="Observaciones")
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)
    
    class Meta:
        verbose_name = "Entrada de Medicamentos"
        verbose_name_plural = "Entradas de Medicamentos"
        ordering = ['-fecha']
        permissions = [
            ('register_entrada', 'Puede registrar entradas'),
        ]

    def clean(self):
        """Valida que el folio no se repita en ninguna entrada."""
        from django.core.exceptions import ValidationError
        
        if self.folio:  # Solo validar si el folio no está vacío
            qs = Entrada.objects.filter(folio=self.folio)
            if self.pk:  # Para actualizaciones
                qs = qs.exclude(pk=self.pk)
            if qs.exists():
                raise ValidationError({
                    'folio': 'Ya existe una entrada con este folio'
                })

    def __str__(self):
        return f"{self.folio} - {self.get_tipo_entrada_display()}"

    def save(self, *args, **kwargs):
        """Autogenera folio solo si no se especificó uno"""
        if not self.folio:
            from .services import generar_folio

            self.folio = generar_folio('ENT', Entrada, 'folio')
            
        super().save(*args, **kwargs)


class DetalleEntrada(models.Model):
    entrada = models.ForeignKey(Entrada, on_delete=models.CASCADE, related_name='detalles', verbose_name="Entrada")
    medicamento = models.ForeignKey(Medicamento, on_delete=models.PROTECT,verbose_name="Medicamento")
    lote = models.CharField(max_length=50, verbose_name="Número de Lote")
    caducidad = models.DateField(verbose_name="Fecha de Caducidad")
    cantidad = models.PositiveIntegerField(verbose_name="Cantidad")
    precio_unitario = models.DecimalField(max_digits=10, decimal_places=2, verbose_name="Precio Unitario")
    presentacion = models.ForeignKey(Presentacion, on_delete=models.PROTECT, verbose_name="Presentación")
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Detalle de Entrada"
        verbose_name_plural = "Detalles de Entrada"
        unique_together = ('entrada', 'medicamento', 'lote')

    def __str__(self):
        return f"{self.medicamento.clave} - Lote: {self.lote}"

    @property
    def total(self):
        return self.cantidad * self.precio_unitario
    

class Salida(models.Model):
    lote = models.ForeignKey(Lote, on_delete=models.CASCADE)
    cantidad = models.IntegerField()
    fecha_hora = models.DateTimeField(auto_now_add=True)

    @property
    def dia_semana(self):
        return self.fecha_hora.strftime('%A')

    def __str__(self):
        return f"Salida {self.id} - Lote {self.lote.id}"
    
class MedicamentoNoDisponibleTransferencia(models.Model):
    transferencia = models.ForeignKey(
        SalidaTransferencia,
        on_delete=models.CASCADE,
        related_name='medicamentos_no_disponibles'
    )
    medicamento_descripcion = models.CharField(max_length=200)
    cantidad_solicitada = models.IntegerField()
    motivo = models.TextField()
    registrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True
    )
    fecha_registro = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['medicamento_descripcion']

    def __str__(self):
        return f"{self.medicamento_descripcion} - {self.transferencia.folio}"
    
    
class CatalogoAntibioticosWHO(models.Model):
    codigo_atc = models.CharField(max_length=20, unique=True, db_index=True)

    categoria_aware = models.CharField(
        max_length=10,
        choices=[
            ('Access', 'Access'),
            ('Watch', 'Watch'),
            ('Reserve', 'Reserve')
        ],
    )

    valor_atc = models.DecimalField(
        max_digits=10,
        decimal_places=4,
        blank=True,
        null=True
    )

    fuente_valor_atc = models.CharField(
        max_length=30,
        blank=True,
        null=True,
        choices=[
            ('herramienta_calculo', 'Herramienta de cálculo'),
            ('manual', 'Captura manual')
        ],
    )

    class Meta:
        verbose_name = "Catálogo WHO AWaRe/ATC"
        verbose_name_plural = "Catálogo WHO AWaRe/ATC"

    def __str__(self):
        return f"{self.codigo_atc} ({self.categoria_aware})"
    

# Señales

@receiver(post_save, sender=DetalleEntrada)
def sumar_existencia(sender, instance, created, **kwargs):
    if not created:
        return

    lote_codigo = instance.lote
    cantidad = instance.cantidad

    if instance.presentacion and instance.presentacion.nombre.upper() == "CAJA":
        cantidad *= instance.presentacion.unidades_por_caja

    entrada = instance.entrada
    fuente_nombre = (
        entrada.fuente_financiamiento.nombre
        if entrada.fuente_financiamiento else None
    )

    with transaction.atomic():
        try:
            lote_obj = Lote.objects.select_for_update().get(
                lote_codigo=lote_codigo,
                medicamento=instance.medicamento
            )
            lote_obj.existencia += cantidad
            lote_obj.costo_unitario = instance.precio_unitario
            lote_obj.fecha_caducidad = instance.caducidad
            lote_obj.presentacion = instance.presentacion
            lote_obj.origen = entrada.tipo_entrada
            lote_obj.contrato = entrada.contrato
            lote_obj.fuente_financiamiento = fuente_nombre
            lote_obj.save()
        except Lote.DoesNotExist:
            Lote.objects.create(
                id=f"LOT-{uuid.uuid4().hex[:10].upper()}",
                medicamento=instance.medicamento,
                lote_codigo=lote_codigo,
                fecha_caducidad=instance.caducidad,
                existencia=cantidad,
                presentacion=instance.presentacion,
                costo_unitario=instance.precio_unitario,
                origen=entrada.tipo_entrada,
                contrato=entrada.contrato,
                fuente_financiamiento=fuente_nombre
            )


def enviar_alerta_stock(lote, cpm_del_medicamento, existencia_total=None):
    existencia_actual = lote.existencia if existencia_total is None else existencia_total
    # Calcular información adicional útil
    porcentaje_stock = (existencia_actual / cpm_del_medicamento * 100) if cpm_del_medicamento > 0 else 0
    dias_restantes = (existencia_actual / (cpm_del_medicamento / 30)) if cpm_del_medicamento > 0 else 0
    
    # Determinar nivel de criticidad
    if existencia_actual <= (cpm_del_medicamento * 0.25):
        nivel = "CRÍTICO"
        color = "#dc3545"
    elif existencia_actual <= (cpm_del_medicamento * 0.5):
        nivel = "BAJO"
        color = "#ffc107"
    else:
        nivel = "NORMAL"
        color = "#28a745"
    
    # ← ESCAPAR TODOS LOS VALORES DINÁMICOS
    descripcion_safe = html.escape(lote.medicamento.descripcion)
    clave_safe = html.escape(lote.medicamento.clave)
    lote_codigo_safe = html.escape(lote.lote_codigo)
    presentacion_safe = html.escape(lote.presentacion.nombre if lote.presentacion else 'N/A')
    
    asunto = f"⚠️ Stock {nivel}: {lote.medicamento.descripcion}"  # El asunto está bien sin escapar
    
    mensaje_texto = f"""
    ALERTA DE STOCK - {nivel}
    
    Fecha: {now().strftime('%d/%m/%Y %H:%M')}
    
    INFORMACIÓN DEL MEDICAMENTO:
    - Clave: {lote.medicamento.clave}
    - Descripción: {lote.medicamento.descripcion}
    - Presentación: {lote.presentacion.nombre if lote.presentacion else 'N/A'}
    
    INFORMACIÓN DEL LOTE:
    - Código de Lote: {lote.lote_codigo}
    - Existencia total del medicamento: {existencia_actual} unidades
    - Fecha de Caducidad: {lote.fecha_caducidad.strftime('%d/%m/%Y')}
    
    ANÁLISIS DE CONSUMO:
    - CPM (Consumo Promedio Mensual): {cpm_del_medicamento} unidades
    - Porcentaje de Stock: {porcentaje_stock:.1f}%
    - Días de Stock Restantes: ~{dias_restantes:.0f} días
    
    ACCIÓN REQUERIDA: Revisar inventario y solicitar reabastecimiento
    
    ---
    Sistema de Gestión de Farmacia - Hospital
    """
    
    # ← USAR LAS VERSIONES ESCAPADAS EN EL HTML
    mensaje_html = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="UTF-8">
        <style>
            body {{
                font-family: Arial, sans-serif;
                line-height: 1.6;
                color: #333;
                max-width: 600px;
                margin: 0 auto;
                padding: 20px;
            }}
            .header {{
                background: linear-gradient(135deg, {color} 0%, {color}dd 100%);
                color: white;
                padding: 20px;
                border-radius: 10px 10px 0 0;
                text-align: center;
            }}
            .header h1 {{
                margin: 0;
                font-size: 24px;
            }}
            .nivel-badge {{
                display: inline-block;
                background: rgba(255,255,255,0.3);
                padding: 5px 15px;
                border-radius: 20px;
                margin-top: 10px;
                font-weight: bold;
            }}
            .content {{
                background: #f8f9fa;
                padding: 20px;
                border-radius: 0 0 10px 10px;
            }}
            .info-box {{
                background: white;
                padding: 15px;
                margin: 15px 0;
                border-radius: 8px;
                border-left: 4px solid {color};
                box-shadow: 0 2px 4px rgba(0,0,0,0.1);
            }}
            .info-box h3 {{
                margin-top: 0;
                color: {color};
                font-size: 16px;
            }}
            .info-row {{
                display: flex;
                justify-content: space-between;
                padding: 8px 0;
                border-bottom: 1px solid #e9ecef;
            }}
            .info-row:last-child {{
                border-bottom: none;
            }}
            .label {{
                font-weight: bold;
                color: #666;
            }}
            .value {{
                color: #333;
            }}
            .alert-box {{
                background: #fff3cd;
                border: 1px solid #ffc107;
                padding: 15px;
                border-radius: 8px;
                margin: 20px 0;
                text-align: center;
            }}
            .progress-bar {{
                width: 100%;
                height: 30px;
                background: #e9ecef;
                border-radius: 15px;
                overflow: hidden;
                margin: 10px 0;
            }}
            .progress-fill {{
                height: 100%;
                background: {color};
                width: {porcentaje_stock}%;
                display: flex;
                align-items: center;
                justify-content: center;
                color: white;
                font-weight: bold;
            }}
            .footer {{
                text-align: center;
                margin-top: 20px;
                color: #666;
                font-size: 12px;
            }}
        </style>
    </head>
    <body>
        <div class="header">
            <h1>⚠️ ALERTA DE STOCK</h1>
            <div class="nivel-badge">NIVEL: {nivel}</div>
        </div>
        
        <div class="content">
            <p><strong>📅 Fecha:</strong> {now().strftime('%d/%m/%Y a las %H:%M hrs')}</p>
            
            <div class="info-box">
                <h3>💊 INFORMACIÓN DEL MEDICAMENTO</h3>
                <div class="info-row">
                    <span class="label">Clave:</span>
                    <span class="value">{clave_safe}</span>
                </div>
                <div class="info-row">
                    <span class="label">Descripción:</span>
                    <span class="value">{descripcion_safe}</span>
                </div>
                <div class="info-row">
                    <span class="label">Presentación:</span>
                    <span class="value">{presentacion_safe}</span>
                </div>
            </div>
            
            <div class="info-box">
                <h3>🧾 INFORMACIÓN DEL LOTE</h3>
                <div class="info-row">
                    <span class="label">Código de Lote:</span>
                    <span class="value">{lote_codigo_safe}</span>
                </div>
                <div class="info-row">
                    <span class="label">Existencia total del medicamento:</span>
                    <span class="value" style="color: {color}; font-weight: bold;">{existencia_actual} unidades</span>
                </div>
                <div class="info-row">
                    <span class="label">Fecha de Caducidad:</span>
                    <span class="value">{lote.fecha_caducidad.strftime('%d/%m/%Y')}</span>
                </div>
            </div>
            
            <div class="info-box">
                <h3>📊 ANÁLISIS DE CONSUMO</h3>
                <div class="info-row">
                    <span class="label">CPM (Consumo Promedio Mensual):</span>
                    <span class="value">{cpm_del_medicamento} unidades</span>
                </div>
                <div class="info-row">
                    <span class="label">Días de Stock Restantes:</span>
                    <span class="value">~{dias_restantes:.0f} días</span>
                </div>
            </div>
            
            <div style="margin: 20px 0;">
                <strong>Nivel de Stock:</strong>
                <div class="progress-bar">
                    <div class="progress-fill">{porcentaje_stock:.1f}%</div>
                </div>
            </div>
            
            <div class="alert-box">
                <strong>⚡ ACCIÓN REQUERIDA</strong><br>
                Revisar inventario y solicitar reabastecimiento inmediato
            </div>
        </div>
        
        <div class="footer">
            <p>Sistema de Gestión de Farmacia - Hospital<br>
            Este es un mensaje automático, por favor no responder.</p>
        </div>
    </body>
    </html>
    """
    
    destinatario = getattr(settings, 'CORREO_FARMACIA', '').strip()
    if not destinatario:
        logger.warning(
            "Alerta de stock detectada para %s, pero no hay correo de farmacia configurado",
            lote.medicamento_id,
        )
        return

    msg = EmailMultiAlternatives(
        asunto, 
        mensaje_texto, 
        settings.DEFAULT_FROM_EMAIL, 
        [destinatario],
    )
    msg.attach_alternative(mensaje_html, "text/html")
    msg.send()
    


@receiver(post_save, sender=Lote)
def verificar_existencia_cpm(sender, instance, **kwargs):
    # Las actualizaciones internas de la bandera no deben volver a evaluar la alerta.
    if kwargs.get('update_fields') == frozenset({'alerta_stock_enviada'}):
        return

    medicamento_id = instance.medicamento_id
    lote_id = instance.pk

    def evaluar_despues_del_commit():
        from .cpm import actualizar_cpm_medicamento

        cpm_real = actualizar_cpm_medicamento(medicamento_id).valor
        lotes = Lote.objects.filter(medicamento_id=medicamento_id)
        existencia_total = lotes.aggregate(total=models.Sum('existencia'))['total'] or 0
        alerta_enviada = lotes.filter(alerta_stock_enviada=True).exists()
        stock_bajo = cpm_real > 0 and existencia_total <= cpm_real * 0.5

        if stock_bajo and not alerta_enviada:
            lotes.update(alerta_stock_enviada=True)
            try:
                lote = Lote.objects.select_related('medicamento', 'presentacion').get(pk=lote_id)
                enviar_alerta_stock(lote, cpm_real, existencia_total)
            except Exception:
                logger.exception(
                    "No se pudo enviar la alerta de stock del medicamento %s",
                    medicamento_id,
                )
                lotes.update(alerta_stock_enviada=False)
        elif not stock_bajo and alerta_enviada:
            lotes.update(alerta_stock_enviada=False)

    transaction.on_commit(evaluar_despues_del_commit)


@receiver([post_save, post_delete], sender=RecetaMedicamento)
def actualizar_cpm_por_salida(sender, instance, **kwargs):
    """Mantiene el CPM sincronizado al crear, corregir o eliminar una salida."""
    medicamento_id = instance.medicamento_id

    def actualizar_despues_del_commit():
        from .cpm import actualizar_cpm_medicamento
        actualizar_cpm_medicamento(medicamento_id)

    transaction.on_commit(actualizar_despues_del_commit)
