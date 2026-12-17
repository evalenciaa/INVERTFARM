from django.conf import settings
from django.core.mail import send_mail
from django.db.models import F, IntegerField, Sum, Value
from django.db.models.functions import Coalesce
from django.utils import timezone

from .models import Lote


def verificar_alertas_cpm():
    """Recalcula CPM y envía el resumen diario al único correo de farmacia.

    Se invoca desde el comando de Django para que Windows Task Scheduler no
    dependa de Redis ni de procesos Celery residentes.
    """
    from .cpm import actualizar_todos_los_cpm

    # La alerta siempre parte del consumo real de los últimos tres meses.
    actualizar_todos_los_cpm()

    inventario = Lote.objects.values(
        'medicamento__id',
        'medicamento__clave',
        'medicamento__descripcion',
    ).annotate(
        existencia_total=Sum('existencia'),
        cpm_medicamento=Coalesce(
            F('medicamento__cpm_medicamento__valor'),
            Value(0),
            output_field=IntegerField(),
        ),
    )

    alertas = []
    for item in inventario:
        cpm = item['cpm_medicamento']
        existencia = item['existencia_total'] or 0
        if cpm > 0 and existencia <= cpm * 0.5:
            alertas.append({
                'medicamento': item['medicamento__descripcion'],
                'clave': item['medicamento__clave'],
                'existencia': existencia,
                'cpm': cpm,
                'porcentaje': round((existencia / cpm) * 100, 1),
            })

    if not alertas:
        return 'No hay alertas de stock'

    mensaje = 'Se detectaron medicamentos con stock bajo:\n\n'
    for alerta in alertas:
        mensaje += (
            f"- {alerta['medicamento']} ({alerta['clave']})\n"
            f"  Existencia: {alerta['existencia']} | CPM: {alerta['cpm']} | "
            f"{alerta['porcentaje']}%\n\n"
        )

    destinatario = getattr(settings, 'CORREO_FARMACIA', '').strip()
    if not destinatario:
        return f'Alertas detectadas sin correo de farmacia configurado: {len(alertas)}'

    send_mail(
        f"Alertas de Stock Bajo - {timezone.now().strftime('%d/%m/%Y')}",
        mensaje,
        settings.DEFAULT_FROM_EMAIL,
        [destinatario],
        fail_silently=False,
    )
    return f'Alertas enviadas: {len(alertas)}'
