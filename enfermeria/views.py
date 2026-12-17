import os
from django.conf import settings
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required, user_passes_test, permission_required
from django.contrib import messages
from django.db import transaction
from django.db.models import Q, Count, Sum
from django.http import JsonResponse, HttpResponse
from django.utils import timezone
from django.views.decorators.http import require_http_methods
from django.views.decorators.cache import never_cache
from datetime import datetime, timedelta
from .models import Colectivo, ColectivoMedicamento
from .forms import ColectivoForm
from farmacia.models import Medicamento, Paciente, Lote
from farmacia.decorators import group_required


def farmacia_requerida(user):
    """Verifica que el usuario sea de farmacia"""
    return user.is_authenticated and (user.rol in {'FARMACIA', 'JEFE_FARMACIA'} or user.is_superuser)


def es_jefe_enfermeria(user):
    return user.is_superuser or user.rol == 'JEFE_ENFERMERIA'


def colectivos_visibles_por_enfermeria(user):
    """El personal ve lo propio; la jefatura administra todo el módulo."""
    colectivos = Colectivo.objects.all()
    return colectivos if es_jefe_enfermeria(user) else colectivos.filter(enfermero_solicitante=user)


def medicamentos_permitidos_en_colectivos():
    """Medicamentos activos sin ninguna marca de clasificación antibiótica."""
    return Medicamento.objects.filter(
        activo=True,
        es_antibiotico=False,
    ).filter(
        Q(codigo_atc__isnull=True) | Q(codigo_atc='')
    )


def medicamentos_permitidos_en_colectivos_antibioticos():
    """Medicamentos activos marcados como antibiótico o con código ATC."""
    return Medicamento.objects.filter(activo=True).filter(
        Q(es_antibiotico=True) |
        (Q(codigo_atc__isnull=False) & ~Q(codigo_atc=''))
    )


def ids_colectivos_antibioticos():
    """IDs de colectivos que contienen medicamentos clasificados como antibióticos."""
    return ColectivoMedicamento.objects.filter(
        Q(medicamento__es_antibiotico=True) |
        (Q(medicamento__codigo_atc__isnull=False) & ~Q(medicamento__codigo_atc=''))
    ).values('colectivo_id')


# ===== VISTA PRINCIPAL DE ENFERMERÍA =====
@never_cache
@login_required(login_url='login')
@require_http_methods(['GET'])
@group_required('Enfermero', 'Jefe de Enfermería')
@permission_required('enfermeria.view_colectivo', raise_exception=True)
def enfermeria_principal(request):
    """
    Vista principal del módulo de enfermería
    Muestra tarjeta de acceso a colectivos
    """
    return render(request, 'enfermeria.html', {
        'user': request.user
    })


# ===== LISTA DE COLECTIVOS (ENFERMERÍA) =====
@never_cache
@login_required(login_url='login')
@require_http_methods(['GET'])
@group_required('Enfermero', 'Jefe de Enfermería')
@permission_required('enfermeria.view_colectivo', raise_exception=True)
def lista_colectivos_enfermeria(request):
    """
    Vista de lista de colectivos para enfermería
    Muestra todos los colectivos creados por el enfermero
    """
    # Filtros
    estado_filtro = request.GET.get('estado', '')
    busqueda = request.GET.get('q', '')
    
    # Query base - solo colectivos del enfermero actual
    colectivos = colectivos_visibles_por_enfermeria(request.user).exclude(
        id__in=ids_colectivos_antibioticos()
    ).select_related(
        'paciente',
        'servicio',
        'enfermero_solicitante', 
        'farmaceutico_asignado'
    ).prefetch_related('medicamentos')
    
    # Aplicar filtros
    if estado_filtro:
        colectivos = colectivos.filter(estado=estado_filtro)
    
    if busqueda:
        colectivos = colectivos.filter(
            Q(folio__icontains=busqueda) |
            Q(paciente__nombre_completo__icontains=busqueda) |
            Q(numero_cama__icontains=busqueda)
        )
    
    # Estadísticas
    stats = {
        'total': colectivos.count(),
        'pendientes': colectivos.filter(estado='PENDIENTE').count(),
        'respondidos': colectivos.filter(estado='RESPONDIDO').count(),
        'completados': colectivos.filter(estado='COMPLETADO').count(),
        'cancelados': colectivos.filter(estado='CANCELADO').count(),
    }
    
    return render(request, 'lista_colectivos.html', {
        'colectivos': colectivos,
        'stats': stats,
        'estado_filtro': estado_filtro,
        'busqueda': busqueda,
        'user': request.user
    })


@never_cache
@login_required(login_url='login')
@require_http_methods(['GET'])
@group_required('Enfermero', 'Jefe de Enfermería')
@permission_required('enfermeria.view_colectivo', raise_exception=True)
def lista_colectivos_antibioticos(request):
    """Lista los colectivos de antibióticos creados por el enfermero actual."""
    estado_filtro = request.GET.get('estado', '')
    busqueda = request.GET.get('q', '')

    colectivos = colectivos_visibles_por_enfermeria(request.user).filter(
        id__in=ids_colectivos_antibioticos(),
    ).select_related(
        'paciente', 'servicio', 'enfermero_solicitante', 'farmaceutico_asignado'
    ).prefetch_related('medicamentos').distinct()

    if estado_filtro:
        colectivos = colectivos.filter(estado=estado_filtro)
    if busqueda:
        colectivos = colectivos.filter(
            Q(folio__icontains=busqueda) |
            Q(paciente__nombre_completo__icontains=busqueda) |
            Q(numero_cama__icontains=busqueda)
        )

    stats = {
        'total': colectivos.count(),
        'pendientes': colectivos.filter(estado='PENDIENTE').count(),
        'respondidos': colectivos.filter(estado='RESPONDIDO').count(),
        'completados': colectivos.filter(estado='COMPLETADO').count(),
        'cancelados': colectivos.filter(estado='CANCELADO').count(),
    }
    return render(request, 'lista_colectivos_antibioticos.html', {
        'colectivos': colectivos,
        'stats': stats,
        'estado_filtro': estado_filtro,
        'busqueda': busqueda,
        'user': request.user,
        'modulo_antibioticos': True,
    })


@never_cache
@login_required(login_url='login')
@require_http_methods(['GET', 'POST'])
@group_required('Enfermero', 'Jefe de Enfermería')
@permission_required('enfermeria.create_colectivo', raise_exception=True)
def crear_colectivo(request):
    """
    Formulario para crear un nuevo colectivo (Paciente o Stock)
    """
    if request.method == 'POST':
        # ✅ MANEJAR CREACIÓN DE PACIENTE NUEVO
        post_data = request.POST.copy()  # Copiar para poder modificar
        tipo_colectivo = post_data.get('tipo_colectivo')
        
        if tipo_colectivo == 'PACIENTE':
            paciente_id = post_data.get('paciente')
            paciente_nombre = post_data.get('paciente-input', '').strip()
            
            # Si no hay ID pero sí hay nombre, crear el paciente nuevo
            if not paciente_id and paciente_nombre:
                try:
                    paciente_nuevo = Paciente.objects.create(
                        nombre_completo=paciente_nombre
                    )
                    post_data['paciente'] = paciente_nuevo.id  # ← Actualizar datos POST
                except Exception as e:
                    messages.error(request, f'Error al crear paciente: {str(e)}')
        
        # Crear formulario con los datos actualizados
        form = ColectivoForm(post_data)
        
        # Obtener medicamentos
        medicamentos_ids = request.POST.getlist('medicamento_id[]')
        cantidades = request.POST.getlist('cantidad[]')
        
        if form.is_valid():
            # Validar que haya al menos un medicamento
            try:
                medicamentos_validos = [
                    (str(med_id).strip(), int(cant))
                    for med_id, cant in zip(medicamentos_ids, cantidades)
                    if med_id and cant and int(cant) > 0
                ]
            except (TypeError, ValueError):
                medicamentos_validos = []
            
            if not medicamentos_validos:
                messages.error(request, 'Debe agregar al menos un medicamento al colectivo')
                return render(request, 'crear_colectivo.html', {
                    'form': form,
                    'medicamentos': medicamentos_permitidos_en_colectivos().order_by('descripcion')
                })

            ids_solicitados = {med_id for med_id, _ in medicamentos_validos}
            if len(ids_solicitados) != len(medicamentos_validos):
                messages.error(request, 'No puedes agregar el mismo medicamento más de una vez.')
                return render(request, 'crear_colectivo.html', {
                    'form': form,
                    'medicamentos': medicamentos_permitidos_en_colectivos().order_by('descripcion')
                })

            medicamentos_encontrados = {
                str(pk): medicamento
                for pk, medicamento in medicamentos_permitidos_en_colectivos()
                .in_bulk(ids_solicitados)
                .items()
            }
            if len(medicamentos_encontrados) != len(ids_solicitados):
                messages.error(
                    request,
                    'Los colectivos generales no permiten medicamentos antibióticos ni medicamentos con código ATC.'
                )
                return render(request, 'crear_colectivo.html', {
                    'form': form,
                    'medicamentos': medicamentos_permitidos_en_colectivos().order_by('descripcion')
                })
            
            try:
                with transaction.atomic():
                    # Crear colectivo
                    colectivo = form.save(commit=False)
                    colectivo.enfermero_solicitante = request.user
                    colectivo.estado = 'PENDIENTE'
                    colectivo.save()
                    
                    # Agregar medicamentos
                    for med_id, cantidad in medicamentos_validos:
                        ColectivoMedicamento.objects.create(
                            colectivo=colectivo,
                            medicamento=medicamentos_encontrados[med_id],
                            cantidad_solicitada=cantidad
                        )
                        
                    from enfermeria.models import enviar_notificacion_colectivo
                    enviar_notificacion_colectivo(colectivo)
                    
                    # Mensaje según el tipo
                    if colectivo.tipo_colectivo == 'PACIENTE':
                        mensaje = f'Colectivo {colectivo.folio} para paciente {colectivo.paciente.nombre_completo} creado exitosamente'
                    else:
                        mensaje = f'Colectivo de stock {colectivo.folio} para {colectivo.servicio} ({colectivo.get_turno_display()}) creado exitosamente'
                    
                    messages.success(request, mensaje)
                    return redirect('detalle_colectivo_enfermeria', colectivo_id=colectivo.id)
                    
            except Exception as e:
                messages.error(request, f'Error al crear colectivo: {str(e)}')
        else:
            for field, errors in form.errors.items():
                for error in errors:
                    messages.error(request, f'{field}: {error}')
    else:
        form = ColectivoForm()
    
    # Contexto
    medicamentos = medicamentos_permitidos_en_colectivos().order_by('descripcion')
    
    return render(request, 'crear_colectivo.html', {
        'form': form,
        'medicamentos': medicamentos,
        'user': request.user
    })


@never_cache
@login_required(login_url='login')
@require_http_methods(['GET', 'POST'])
@group_required('Enfermero', 'Jefe de Enfermería')
@permission_required('enfermeria.create_colectivo', raise_exception=True)
def crear_colectivo_antibioticos(request):
    """Crea un colectivo que admite exclusivamente antibióticos o medicamentos con ATC."""
    medicamentos_permitidos = medicamentos_permitidos_en_colectivos_antibioticos()

    if request.method == 'POST':
        post_data = request.POST.copy()
        if post_data.get('tipo_colectivo') == 'PACIENTE':
            paciente_id = post_data.get('paciente')
            paciente_nombre = post_data.get('paciente-input', '').strip()
            if not paciente_id and paciente_nombre:
                try:
                    paciente_nuevo = Paciente.objects.create(nombre_completo=paciente_nombre)
                    post_data['paciente'] = paciente_nuevo.id
                except Exception as exc:
                    messages.error(request, f'Error al crear paciente: {str(exc)}')

        form = ColectivoForm(post_data)
        medicamentos_ids = request.POST.getlist('medicamento_id[]')
        cantidades = request.POST.getlist('cantidad[]')

        if form.is_valid():
            try:
                medicamentos_validos = [
                    (str(med_id).strip(), int(cantidad))
                    for med_id, cantidad in zip(medicamentos_ids, cantidades)
                    if med_id and cantidad and int(cantidad) > 0
                ]
            except (TypeError, ValueError):
                medicamentos_validos = []

            if not medicamentos_validos:
                messages.error(request, 'Debe agregar al menos un antibiótico al colectivo.')
            else:
                ids_solicitados = {med_id for med_id, _ in medicamentos_validos}
                if len(ids_solicitados) != len(medicamentos_validos):
                    messages.error(request, 'No puedes agregar el mismo medicamento más de una vez.')
                else:
                    medicamentos_encontrados = {
                        str(pk): medicamento
                        for pk, medicamento in medicamentos_permitidos.in_bulk(ids_solicitados).items()
                    }
                    if len(medicamentos_encontrados) != len(ids_solicitados):
                        messages.error(
                            request,
                            'El colectivo de antibióticos solo permite medicamentos marcados como '
                            'antibióticos o con código ATC.'
                        )
                    else:
                        try:
                            with transaction.atomic():
                                colectivo = form.save(commit=False)
                                colectivo.enfermero_solicitante = request.user
                                colectivo.estado = 'PENDIENTE'
                                colectivo.save()
                                for med_id, cantidad in medicamentos_validos:
                                    ColectivoMedicamento.objects.create(
                                        colectivo=colectivo,
                                        medicamento=medicamentos_encontrados[med_id],
                                        cantidad_solicitada=cantidad,
                                    )

                                from enfermeria.models import enviar_notificacion_colectivo
                                transaction.on_commit(lambda: enviar_notificacion_colectivo(colectivo))

                            messages.success(
                                request,
                                f'Colectivo de antibióticos {colectivo.folio} creado exitosamente.'
                            )
                            return redirect(
                                'detalle_colectivo_antibioticos', colectivo_id=colectivo.id
                            )
                        except Exception as exc:
                            messages.error(
                                request, f'Error al crear colectivo de antibióticos: {str(exc)}'
                            )
        else:
            for field, errors in form.errors.items():
                for error in errors:
                    messages.error(request, f'{field}: {error}')
    else:
        form = ColectivoForm()

    return render(request, 'crear_colectivo_antibioticos.html', {
        'form': form,
        'medicamentos': medicamentos_permitidos.order_by('descripcion'),
        'user': request.user,
        'modulo_antibioticos': True,
    })
    
    

@require_http_methods(['GET'])
@login_required
@group_required('Enfermero', 'Jefe de Enfermería')
@permission_required('enfermeria.create_colectivo', raise_exception=True)
def buscar_pacientes_autocomplete(request):  # ← Nuevo nombre
    """
    API para autocompletar pacientes por nombre o CURP (para crear colectivos)
    """
    query = request.GET.get('q', '').strip()
    
    if len(query) < 3:
        return JsonResponse({'results': []})
    
    # Buscar por nombre completo o CURP
    pacientes = Paciente.objects.filter(
        Q(nombre_completo__icontains=query) | 
        Q(curp__icontains=query)
    )[:10]
    
    results = []
    for p in pacientes:
        result = {
            'id': p.id,
            'nombre_completo': p.nombre_completo,  # ← Este campo es el correcto
            'curp': p.curp if p.curp else '',
            'fecha_nacimiento': p.fecha_nacimiento.strftime('%d/%m/%Y') if p.fecha_nacimiento else ''
        }
        results.append(result)
    
    return JsonResponse({'results': results})





# ===== VER DETALLE DE COLECTIVO (ENFERMERÍA) =====
@never_cache
@login_required(login_url='login')
@require_http_methods(['GET'])
@group_required('Enfermero', 'Jefe de Enfermería')
@permission_required('enfermeria.view_colectivo', raise_exception=True)
def detalle_colectivo_enfermeria(request, colectivo_id):
    """
    Vista de detalle de un colectivo para enfermería
    Permite editar si está en estado RESPONDIDO
    """
    colectivo = get_object_or_404(
        colectivos_visibles_por_enfermeria(request.user).exclude(
            id__in=ids_colectivos_antibioticos()
        ).select_related('paciente', 'servicio', 'farmaceutico_asignado'),
        id=colectivo_id,
    )
    
    medicamentos = colectivo.medicamentos.select_related('medicamento').all()
    
    return render(request, 'detalle_colectivo.html', {
        'colectivo': colectivo,
        'medicamentos': medicamentos,
        'user': request.user
    })


@never_cache
@login_required(login_url='login')
@require_http_methods(['GET'])
@group_required('Enfermero', 'Jefe de Enfermería')
@permission_required('enfermeria.view_colectivo', raise_exception=True)
def detalle_colectivo_antibioticos(request, colectivo_id):
    """Muestra el detalle de un colectivo de antibióticos del enfermero actual."""
    colectivo = get_object_or_404(
        colectivos_visibles_por_enfermeria(request.user).filter(
            id__in=ids_colectivos_antibioticos()
        ).select_related('paciente', 'servicio', 'farmaceutico_asignado'),
        id=colectivo_id,
    )
    medicamentos = colectivo.medicamentos.select_related('medicamento').all()
    return render(request, 'detalle_colectivo_antibioticos.html', {
        'colectivo': colectivo,
        'medicamentos': medicamentos,
        'user': request.user,
        'modulo_antibioticos': True,
    })


# ===== CANCELAR COLECTIVO =====
@never_cache
@login_required(login_url='login')
@require_http_methods(['POST'])
@group_required('Jefe de Enfermería')
@permission_required('enfermeria.delete_colectivo', raise_exception=True)
def cancelar_colectivo(request, colectivo_id):
    """
    Cancelar un colectivo (solo si está PENDIENTE o RESPONDIDO)
    """
    colectivo = get_object_or_404(
        colectivos_visibles_por_enfermeria(request.user).exclude(id__in=ids_colectivos_antibioticos()),
        id=colectivo_id,
    )
    
    if colectivo.estado in ['PENDIENTE', 'RESPONDIDO']:
        colectivo.estado = 'CANCELADO'
        colectivo.save()
        messages.success(request, f'Colectivo {colectivo.folio} cancelado')
    else:
        messages.error(request, 'No se puede cancelar un colectivo completado')
    
    return redirect('lista_colectivos_enfermeria')


@never_cache
@login_required(login_url='login')
@require_http_methods(['POST'])
@group_required('Jefe de Enfermería')
@permission_required('enfermeria.delete_colectivo', raise_exception=True)
def cancelar_colectivo_antibioticos(request, colectivo_id):
    """Cancela un colectivo de antibióticos propio que siga abierto."""
    colectivo = get_object_or_404(
        colectivos_visibles_por_enfermeria(request.user).filter(id__in=ids_colectivos_antibioticos()),
        id=colectivo_id,
    )
    if colectivo.estado in ['PENDIENTE', 'RESPONDIDO']:
        colectivo.estado = 'CANCELADO'
        colectivo.save(update_fields=['estado', 'updated_at'])
        messages.success(request, f'Colectivo de antibióticos {colectivo.folio} cancelado.')
    else:
        messages.error(request, 'No se puede cancelar un colectivo completado.')
    return redirect('lista_colectivos_antibioticos')


# ===== EDITAR Y REENVIAR COLECTIVO =====
def _editar_colectivo_por_tipo(
    request, colectivo_id, medicamentos_permitidos, colectivos_permitidos,
    detalle_url, etiqueta,
):
    medicamentos_ids = [valor.strip() for valor in request.POST.getlist('medicamento_id[]')]
    cantidades = request.POST.getlist('cantidad[]')
    if len(medicamentos_ids) != len(cantidades):
        messages.error(request, 'La lista de medicamentos está incompleta. Intenta nuevamente.')
        return redirect(detalle_url, colectivo_id=colectivo_id)

    try:
        medicamentos_solicitados = []
        for medicamento_id, cantidad in zip(medicamentos_ids, cantidades):
            if not medicamento_id or not str(cantidad).strip():
                raise ValueError('Todos los medicamentos deben incluir una cantidad.')
            cantidad_entera = int(cantidad)
            if cantidad_entera <= 0:
                raise ValueError('Las cantidades deben ser mayores que cero.')
            medicamentos_solicitados.append((medicamento_id, cantidad_entera))
    except (TypeError, ValueError) as exc:
        messages.error(request, str(exc) or 'Hay una cantidad inválida.')
        return redirect(detalle_url, colectivo_id=colectivo_id)

    if not medicamentos_solicitados:
        messages.error(request, 'Debe haber al menos un medicamento en el colectivo.')
        return redirect(detalle_url, colectivo_id=colectivo_id)
    ids_unicos = {medicamento_id for medicamento_id, _ in medicamentos_solicitados}
    if len(ids_unicos) != len(medicamentos_solicitados):
        messages.error(request, 'No puedes agregar el mismo medicamento más de una vez.')
        return redirect(detalle_url, colectivo_id=colectivo_id)

    medicamentos_encontrados = {
        str(pk): medicamento
        for pk, medicamento in medicamentos_permitidos.in_bulk(ids_unicos).items()
    }
    if ids_unicos - set(medicamentos_encontrados):
        messages.error(request, f'El medicamento no pertenece al módulo de {etiqueta}.')
        return redirect(detalle_url, colectivo_id=colectivo_id)

    try:
        with transaction.atomic():
            colectivo = get_object_or_404(
                colectivos_visibles_por_enfermeria(request.user).filter(
                    pk__in=colectivos_permitidos
                ).select_for_update(),
                id=colectivo_id,
            )
            if colectivo.estado != 'RESPONDIDO':
                messages.error(request, 'Solo se pueden editar colectivos respondidos por farmacia.')
                return redirect(detalle_url, colectivo_id=colectivo.id)

            colectivo.medicamentos.exclude(medicamento_id__in=ids_unicos).delete()
            for medicamento_id, cantidad in medicamentos_solicitados:
                ColectivoMedicamento.objects.update_or_create(
                    colectivo=colectivo,
                    medicamento=medicamentos_encontrados[medicamento_id],
                    defaults={
                        'cantidad_solicitada': cantidad,
                        'cantidad_surtida': 0,
                        'disponible': True,
                        'comentario_farmacia': '',
                    },
                )

            observaciones = request.POST.get('observaciones', '').strip()
            if observaciones:
                colectivo.observaciones_enfermeria = observaciones
            colectivo.estado = 'PENDIENTE'
            colectivo.fecha_respuesta_farmacia = None
            colectivo.respuesta_farmacia = ''
            colectivo.farmaceutico_asignado = None
            colectivo.save(update_fields=[
                'observaciones_enfermeria', 'estado', 'fecha_respuesta_farmacia',
                'respuesta_farmacia', 'farmaceutico_asignado', 'updated_at',
            ])

            from enfermeria.models import enviar_notificacion_colectivo
            transaction.on_commit(lambda: enviar_notificacion_colectivo(colectivo))

        messages.success(request, f'{etiqueta.capitalize()} {colectivo.folio} actualizado y reenviado.')
        return redirect(detalle_url, colectivo_id=colectivo.id)
    except Exception as exc:
        messages.error(request, f'Error al editar {etiqueta}: {str(exc)}')
        return redirect(detalle_url, colectivo_id=colectivo_id)


@never_cache
@login_required(login_url='login')
@require_http_methods(['POST'])
@permission_required('enfermeria.change_colectivo', raise_exception=True)
def editar_colectivo(request, colectivo_id):
    """Actualiza todos los renglones y reenvía un colectivo respondido."""
    return _editar_colectivo_por_tipo(
        request,
        colectivo_id,
        medicamentos_permitidos_en_colectivos(),
        Colectivo.objects.exclude(id__in=ids_colectivos_antibioticos()),
        'detalle_colectivo_enfermeria',
        'colectivo',
    )


@never_cache
@login_required(login_url='login')
@require_http_methods(['POST'])
@permission_required('enfermeria.change_colectivo', raise_exception=True)
def editar_colectivo_antibioticos(request, colectivo_id):
    """Actualiza y reenvía un colectivo de antibióticos respondido."""
    return _editar_colectivo_por_tipo(
        request,
        colectivo_id,
        medicamentos_permitidos_en_colectivos_antibioticos(),
        Colectivo.objects.filter(id__in=ids_colectivos_antibioticos()),
        'detalle_colectivo_antibioticos',
        'colectivo de antibióticos',
    )



@login_required
@require_http_methods(['GET'])
@group_required('Enfermero', 'Jefe de Enfermería')
@permission_required('enfermeria.create_colectivo', raise_exception=True)
def api_buscar_medicamentos(request):
    """API para autocompletado de medicamentos"""
    from farmacia.models import Medicamento
    
    query = request.GET.get('q', '')
    
    if len(query) < 2:
        return JsonResponse({'results': []})
    
    medicamentos = medicamentos_permitidos_en_colectivos().filter(
        Q(clave__icontains=query) | Q(descripcion__icontains=query),
    ).order_by('descripcion')[:50]
    
    results = [{
        'id': med.id,  # ✅ Esto devolverá "MED-0007" (string)
        'clave': med.clave,
        'descripcion': med.descripcion,
        'text': f"{med.clave} - {med.descripcion}"
    } for med in medicamentos]
    
    return JsonResponse({'results': results})


@login_required
@require_http_methods(['GET'])
@group_required('Enfermero', 'Jefe de Enfermería')
@permission_required('enfermeria.create_colectivo', raise_exception=True)
def api_buscar_medicamentos_antibioticos(request):
    """API de autocompletado exclusiva para antibióticos o medicamentos con ATC."""
    query = request.GET.get('q', '')
    if len(query) < 2:
        return JsonResponse({'results': []})

    medicamentos = medicamentos_permitidos_en_colectivos_antibioticos().filter(
        Q(clave__icontains=query) | Q(descripcion__icontains=query),
    ).order_by('descripcion')[:50]
    return JsonResponse({'results': [{
        'id': medicamento.id,
        'clave': medicamento.clave,
        'descripcion': medicamento.descripcion,
        'text': f'{medicamento.clave} - {medicamento.descripcion}',
    } for medicamento in medicamentos]})




# ===== API: BUSCAR PACIENTES =====
@login_required
@require_http_methods(['GET'])
@group_required('Enfermero', 'Jefe de Enfermería')
@permission_required('enfermeria.create_colectivo', raise_exception=True)
def api_buscar_pacientes(request):
    """
    API para autocompletado de pacientes
    """
    query = request.GET.get('q', '')
    
    if len(query) < 2:
        return JsonResponse({'results': []})
    
    pacientes = Paciente.objects.filter(
        Q(nombre_completo__icontains=query) | Q(curp__icontains=query)
    )[:10]
    
    results = [{
        'id': pac.id,
        'nombre': pac.nombre_completo,
        'curp': pac.curp or 'Sin CURP',
        'text': f"{pac.nombre_completo} - {pac.curp or 'Sin CURP'}"
    } for pac in pacientes]
    
    return JsonResponse({'results': results})


# ===== LISTA DE COLECTIVOS (FARMACIA) =====
@never_cache
@login_required(login_url='login')
@require_http_methods(['GET'])
@user_passes_test(farmacia_requerida, login_url='principal')
@permission_required('enfermeria.view_colectivo', raise_exception=True)
def lista_colectivos_farmacia(request):
    """
    Vista de lista de colectivos para farmacia
    Muestra todos los colectivos pendientes y en revisión
    """
    # Filtros
    estado_filtro = request.GET.get('estado', '')
    busqueda = request.GET.get('q', '')
    
    # Query base - todos los colectivos
    colectivos = Colectivo.objects.select_related(
        'paciente',
        'servicio',
        'enfermero_solicitante', 
        'farmaceutico_asignado'
    ).prefetch_related('medicamentos')
    
    # Aplicar filtros
    if estado_filtro:
        colectivos = colectivos.filter(estado=estado_filtro)
    else:
        # Por defecto, mostrar solo pendientes y en revisión
        colectivos = colectivos.exclude(estado__in=['COMPLETADO', 'CANCELADO'])
    
    if busqueda:
        colectivos = colectivos.filter(
            Q(folio__icontains=busqueda) |
            Q(paciente__nombre_completo__icontains=busqueda) |
            Q(numero_cama__icontains=busqueda) |
            Q(enfermero_solicitante__username__icontains=busqueda)
        )
    
    # Estadísticas
    stats = {
        'total': Colectivo.objects.count(),
        'pendientes': Colectivo.objects.filter(estado='PENDIENTE').count(),
        'en_revision': Colectivo.objects.filter(estado='EN_REVISION').count(),
        'completados_hoy': Colectivo.objects.filter(
            estado='COMPLETADO',
            fecha_completado__date=timezone.now().date()
        ).count(),
    }
    
    return render(request, 'farmacia/lista_colectivos_farmacia.html', {
        'colectivos': colectivos,
        'stats': stats,
        'estado_filtro': estado_filtro,
        'busqueda': busqueda,
        'user': request.user
    })


# ===== VER DETALLE Y RESPONDER COLECTIVO (FARMACIA) =====
@never_cache
@login_required(login_url='login')
@require_http_methods(['GET'])
@user_passes_test(farmacia_requerida, login_url='principal')
@permission_required('enfermeria.view_colectivo', raise_exception=True)
def detalle_colectivo_farmacia(request, colectivo_id):
    """
    Vista de detalle de un colectivo para farmacia
    Permite marcar disponibilidad y agregar comentarios
    """
    colectivo = get_object_or_404(
        Colectivo.objects.select_related('paciente', 'servicio', 'enfermero_solicitante'),
        id=colectivo_id
    )
    
    # Cambiar estado a EN_REVISION si está PENDIENTE
    if colectivo.estado == 'PENDIENTE':
        colectivo.estado = 'EN_REVISION'
        colectivo.farmaceutico_asignado = request.user
        colectivo.save()
    
    medicamentos = colectivo.medicamentos.select_related('medicamento').all()
    
    # Obtener existencias disponibles por medicamento
    medicamentos_con_stock = []
    for item in medicamentos:
        # Calcular stock total disponible del medicamento
        stock_total = Lote.objects.filter(
            medicamento=item.medicamento,
            existencia__gt=0
        ).aggregate(total=Sum('existencia'))['total'] or 0
        
        medicamentos_con_stock.append({
            'item': item,
            'stock_disponible': stock_total,
            'suficiente': stock_total >= item.cantidad_solicitada
        })
    
    return render(request, 'farmacia/detalle_colectivo_farmacia.html', {
        'colectivo': colectivo,
        'medicamentos_con_stock': medicamentos_con_stock,
        'user': request.user
    })


# ===== RESPONDER COLECTIVO (FARMACIA) =====
@never_cache
@login_required(login_url='login')
@user_passes_test(farmacia_requerida, login_url='principal')
@require_http_methods(["POST"])
@permission_required('enfermeria.respond_colectivo', raise_exception=True)
def responder_colectivo(request, colectivo_id):
    """
    Farmacia responde al colectivo indicando disponibilidad
    """
    colectivo = get_object_or_404(Colectivo, id=colectivo_id)
    
    if colectivo.estado not in ['PENDIENTE', 'EN_REVISION']:
        messages.error(request, 'Este colectivo ya fue respondido o completado')
        return redirect('detalle_colectivo_farmacia', colectivo_id=colectivo.id)
    
    try:
        # Actualizar respuesta general
        colectivo.respuesta_farmacia = request.POST.get('respuesta_farmacia', '')
        
        # Actualizar disponibilidad de cada medicamento
        for medicamento in colectivo.medicamentos.all():
            disponible = request.POST.get(f'disponible_{medicamento.id}') == 'on'
            comentario = request.POST.get(f'comentario_{medicamento.id}', '')
            
            medicamento.disponible = disponible
            medicamento.comentario_farmacia = comentario
            medicamento.save()
        
        # Cambiar estado a RESPONDIDO
        colectivo.estado = 'RESPONDIDO'
        colectivo.fecha_respuesta_farmacia = timezone.now()
        colectivo.farmaceutico_asignado = request.user
        colectivo.save()
        
        messages.success(request, f'Respuesta enviada a enfermería para colectivo {colectivo.folio}')
        return redirect('lista_colectivos_farmacia')
        
    except Exception as e:
        messages.error(request, f'Error al responder colectivo: {str(e)}')
        return redirect('detalle_colectivo_farmacia', colectivo_id=colectivo.id)


# ===== COMPLETAR SURTIDO DE COLECTIVO =====
@never_cache
@login_required(login_url='login')
@user_passes_test(farmacia_requerida, login_url='principal')
@require_http_methods(["POST"])
@permission_required('enfermeria.complete_colectivo', raise_exception=True)
def completar_colectivo(request, colectivo_id):
    """
    Marca el colectivo como completado y descuenta del inventario
    """
    colectivo = get_object_or_404(Colectivo, id=colectivo_id)
    
    if colectivo.estado != 'EN_REVISION':
        messages.error(request, 'Solo se pueden completar colectivos en revisión')
        return redirect('detalle_colectivo_farmacia', colectivo_id=colectivo.id)
    
    try:
        # Verificar que todos los medicamentos tengan stock suficiente
        for medicamento in colectivo.medicamentos.all():
            cantidad_surtida = int(request.POST.get(f'cantidad_surtida_{medicamento.id}', 0))
            
            # Verificar stock disponible
            stock_total = Lote.objects.filter(
                medicamento=medicamento.medicamento,
                existencia__gt=0
            ).aggregate(total=Sum('existencia'))['total'] or 0
            
            if cantidad_surtida > stock_total:
                messages.error(
                    request, 
                    f'Stock insuficiente para {medicamento.medicamento.descripcion}. '
                    f'Disponible: {stock_total}, Solicitado: {cantidad_surtida}'
                )
                return redirect('detalle_colectivo_farmacia', colectivo_id=colectivo.id)
            
            # Actualizar cantidad surtida
            medicamento.cantidad_surtida = cantidad_surtida
            medicamento.save()
        
        # Descontar del inventario (FEFO - First Expired, First Out)
        for medicamento in colectivo.medicamentos.all():
            cantidad_restante = medicamento.cantidad_surtida
            
            # Obtener lotes ordenados por fecha de caducidad (más próximo primero)
            lotes = Lote.objects.filter(
                medicamento=medicamento.medicamento,
                existencia__gt=0
            ).order_by('fecha_caducidad')
            
            for lote in lotes:
                if cantidad_restante <= 0:
                    break
                
                if lote.existencia >= cantidad_restante:
                    # Este lote tiene suficiente
                    lote.existencia -= cantidad_restante
                    lote.save()
                    cantidad_restante = 0
                else:
                    # Agotar este lote y continuar con el siguiente
                    cantidad_restante -= lote.existencia
                    lote.existencia = 0
                    lote.save()
        
        # Marcar como completado
        colectivo.estado = 'COMPLETADO'
        colectivo.fecha_completado = timezone.now()
        colectivo.farmaceutico_asignado = request.user
        colectivo.save()

        messages.success(request, f'Colectivo {colectivo.folio} completado exitosamente')
        return redirect('generar_pdf_colectivo', colectivo_id=colectivo.id)
        
    except Exception as e:
        messages.error(request, f'Error al completar colectivo: {str(e)}')
        return redirect('detalle_colectivo_farmacia', colectivo_id=colectivo.id)


# ===== GENERAR PDF DEL COLECTIVO =====
@never_cache
@login_required(login_url='login')
@require_http_methods(['GET'])
@permission_required('enfermeria.view_colectivo', raise_exception=True)
def generar_pdf_colectivo(request, colectivo_id):
    """
    Genera PDF con la información del colectivo completado
    """
    colectivo = get_object_or_404(
        Colectivo.objects.select_related('paciente', 'servicio', 'enfermero_solicitante', 'farmaceutico_asignado'),
        id=colectivo_id
    )
    
    if colectivo.estado != 'COMPLETADO':
        messages.error(request, 'Solo se puede generar PDF de colectivos completados')
        return redirect('detalle_colectivo_farmacia', colectivo_id=colectivo.id)
    
    try:
        from reportlab.lib.pagesizes import letter
        from reportlab.lib import colors
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.lib.units import inch
        from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, Image
        from reportlab.lib.enums import TA_CENTER, TA_LEFT
        from io import BytesIO
        
        # Crear buffer para el PDF
        buffer = BytesIO()
        
        # Crear documento
        doc = SimpleDocTemplate(buffer, pagesize=letter, topMargin=0.5*inch)
        elements = []
        styles = getSampleStyleSheet()
        
        # Logo del hospital
        logo_path = os.path.join(settings.BASE_DIR, 'farmacia', 'static', 'farmacia', 'img', 'logo.jpg')
        if os.path.exists(logo_path):
            logo = Image(logo_path, width=3.5*inch, height=0.5*inch)
            elements.append(logo)
            elements.append(Spacer(1, 0.3*inch))
        
        # Título
        title_style = ParagraphStyle(
            'CustomTitle',
            parent=styles['Heading1'],
            fontSize=16,
            textColor=colors.HexColor('#10493E'),
            spaceAfter=20,
            alignment=TA_CENTER
        )
        title = Paragraph(f"COLECTIVO DE MEDICAMENTOS<br/>{colectivo.folio}", title_style)
        elements.append(title)
        elements.append(Spacer(1, 0.2*inch))
        
        # Los colectivos de stock no tienen paciente y algunos expedientes no
        # registran fecha de nacimiento. El comprobante debe permanecer disponible.
        es_colectivo_stock = colectivo.paciente is None
        if es_colectivo_stock:
            info_data = [
                ['INFO. DEL COLECTIVO', ''],
                ['Tipo:', 'Colectivo para Stock'],
                ['Número de Cama:', colectivo.numero_cama or 'N/A'],
                ['Servicio:', colectivo.servicio or 'N/A'],
                ['', ''],
                ['FECHAS Y RESPONSABLES', ''],
            ]
            fila_seccion = 5
        else:
            info_data = [
                ['INFO. DEL PACIENTE', ''],
                ['Nombre:', colectivo.paciente.nombre_completo],
                ['CURP:', colectivo.paciente.curp or 'N/A'],
                [
                    'Fecha de Nacimiento:',
                    colectivo.paciente.fecha_nacimiento.strftime('%d/%m/%Y')
                    if colectivo.paciente.fecha_nacimiento else 'N/A',
                ],
                ['Número de Cama:', colectivo.numero_cama or 'N/A'],
                ['Servicio:', colectivo.servicio or 'N/A'],
                ['', ''],
                ['INFO. DEL COLECTIVO', ''],
            ]
            fila_seccion = 7

        info_data.extend([
            ['Fecha de Solicitud:', timezone.localtime(colectivo.fecha_solicitud).strftime('%d/%m/%Y %H:%M') if colectivo.fecha_solicitud else 'N/A'],
            ['Fecha de Surtido:', timezone.localtime(colectivo.fecha_completado).strftime('%d/%m/%Y %H:%M') if colectivo.fecha_completado else 'N/A'],
            ['Enfermero(a):', colectivo.enfermero_solicitante.get_full_name() or colectivo.enfermero_solicitante.username],
            ['Farmacéutico(a):', colectivo.farmaceutico_asignado.get_full_name() or colectivo.farmaceutico_asignado.username if colectivo.farmaceutico_asignado else 'N/A'],
        ])
        
        info_table = Table(info_data, colWidths=[2*inch, 4.5*inch])
        info_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#10493E')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
            ('BACKGROUND', (0, fila_seccion), (-1, fila_seccion), colors.HexColor('#10493E')),
            ('TEXTCOLOR', (0, fila_seccion), (-1, fila_seccion), colors.whitesmoke),
            ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTNAME', (0, fila_seccion), (-1, fila_seccion), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, -1), 10),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('LEFTPADDING', (0, 0), (-1, -1), 10),
            ('RIGHTPADDING', (0, 0), (-1, -1), 10),
            ('TOPPADDING', (0, 0), (-1, -1), 8),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 8),
        ]))
        elements.append(info_table)
        elements.append(Spacer(1, 0.3*inch))
        
        # Tabla de medicamentos
        medicamentos_data = [['#', 'CLAVE', 'DESCRIPCIÓN', 'SOLICITADO', 'SURTIDO']]
        
        for idx, item in enumerate(colectivo.medicamentos.all(), 1):
            medicamentos_data.append([
                str(idx),
                item.medicamento.clave,
                item.medicamento.descripcion[:50],
                str(item.cantidad_solicitada),
                str(item.cantidad_surtida)
            ])
        
        medicamentos_table = Table(medicamentos_data, colWidths=[0.5*inch, 1*inch, 3*inch, 1*inch, 1*inch])
        medicamentos_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#10493E')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
            ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
            ('ALIGN', (2, 1), (2, -1), 'LEFT'),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, -1), 9),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#f0f0f0')]),
        ]))
        elements.append(medicamentos_table)
        
        # Observaciones
        if colectivo.observaciones_enfermeria:
            elements.append(Spacer(1, 0.2*inch))
            obs_style = ParagraphStyle('Observaciones', parent=styles['Normal'], fontSize=9)
            elements.append(Paragraph(f"<b>Observaciones de Enfermería:</b> {colectivo.observaciones_enfermeria}", obs_style))
        
        # Construir PDF
        doc.build(elements)
        
        # Obtener PDF
        pdf = buffer.getvalue()
        buffer.close()
        
        # Respuesta HTTP
        response = HttpResponse(content_type='application/pdf')
        response['Content-Disposition'] = f'attachment; filename="Colectivo_{colectivo.folio}.pdf"'
        response.write(pdf)
        
        return response
        
    except Exception as e:
        messages.error(request, f'Error al generar PDF: {str(e)}')
        return redirect('detalle_colectivo_farmacia', colectivo_id=colectivo.id)
    
@never_cache
@login_required
@require_http_methods(['POST'])
@permission_required('enfermeria.change_colectivo', raise_exception=True)
def editar_reenviar_colectivo(request, colectivo_id):
    """Vista para editar y reenviar un colectivo que fue respondido por farmacia"""
    colectivo = get_object_or_404(Colectivo, id=colectivo_id)
    
    # Verificar que el usuario sea el solicitante
    if colectivo.enfermero_solicitante != request.user:
        messages.error(request, "No tienes permiso para editar este colectivo.")
        return redirect('detalle_colectivo_enfermeria', colectivo_id=colectivo_id)
    
    # Verificar que el colectivo esté en estado RESPONDIDO
    if colectivo.estado != 'RESPONDIDO':
        messages.error(request, "Solo puedes editar colectivos en estado RESPONDIDO.")
        return redirect('detalle_colectivo_enfermeria', colectivo_id=colectivo_id)
    
    if request.method == 'POST':
        comentario_reenvio = request.POST.get('comentario_reenvio', '').strip()
        
        if not comentario_reenvio:
            messages.error(request, "Debes agregar un comentario explicando los cambios.")
            return redirect('detalle_colectivo_enfermeria', colectivo_id=colectivo_id)
        
        try:
            with transaction.atomic():
                # Actualizar cantidades de los medicamentos (CAMBIO AQUÍ)
                items_actualizados = []
                for item in colectivo.medicamentos.all():  # ← Cambio de .items a .medicamentos
                    nueva_cantidad = request.POST.get(f'cantidad_{item.id}')
                    if nueva_cantidad:
                        nueva_cantidad = int(nueva_cantidad)
                        if nueva_cantidad != item.cantidad_solicitada:
                            items_actualizados.append({
                                'medicamento': item.medicamento.descripcion,
                                'cantidad_anterior': item.cantidad_solicitada,
                                'cantidad_nueva': nueva_cantidad
                            })
                        item.cantidad_solicitada = nueva_cantidad
                        item.save()
                
                # Actualizar observaciones agregando el comentario de reenvío
                observaciones_actualizadas = f"{colectivo.observaciones_enfermeria}\n\n--- REENVÍO ---\n{comentario_reenvio}"
                colectivo.observaciones_enfermeria = observaciones_actualizadas
                
                # Cambiar estado a PENDIENTE
                colectivo.estado = 'PENDIENTE'
                colectivo.fecha_respuesta_farmacia = None
                colectivo.respuesta_farmacia = ""
                colectivo.save()
                
                messages.success(request, f'Colectivo {colectivo.folio} reenviado exitosamente a farmacia.')
                
            return redirect('lista_colectivos_enfermeria')
            
        except Exception as e:
            messages.error(request, f'Error al reenviar el colectivo: {str(e)}')
            return redirect('detalle_colectivo_enfermeria', colectivo_id=colectivo_id)
    
    return redirect('detalle_colectivo_enfermeria', colectivo_id=colectivo_id)
