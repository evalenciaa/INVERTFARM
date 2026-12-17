import json
import re
import threading
from datetime import date, timedelta
from io import BytesIO
from unittest.mock import patch

from django.contrib.auth.models import Group, Permission
from django.contrib import admin
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core import mail
from django.core.exceptions import ValidationError
from django.db import IntegrityError, close_old_connections, transaction
from django.test import (
    Client, TestCase, TransactionTestCase, override_settings, skipUnlessDBFeature,
)
from django.urls import reverse
from django.utils import timezone
from openpyxl import Workbook, load_workbook
from rest_framework.test import APIClient
from axes.models import AccessAttempt, AccessFailureLog, AccessLog

from .models import (
    Almacen, DetalleEntrada, DetalleSalidaTransferencia, Entrada,
    CPMMedicamento, FolioConsecutivo, FuenteFinanciamiento, Institucion, Lote,
    Medicamento, Paciente, Presentacion, Receta, RecetaMedicamento,
    MedicamentoNoSurtido, MedicamentoNoDisponibleTransferencia,
    SalidaTransferencia, UsuarioPersonalizado, CatalogoAntibioticosWHO,
    TrabajoRespaldo, ConfiguracionGrupoAcceso,
)
from enfermeria.models import Colectivo, ColectivoMedicamento
from auditoria.models import Bitacora
from .cpm import actualizar_cpm_medicamento, calcular_estado_inventario, periodo_cpm
from .services import descontar_lotes, surtir_fefo
from .tasks import verificar_alertas_cpm
from .access import PERFILES, sincronizar_perfil
from .forms import CargaMasivaForm
from .views import backup_views


def conceder(user, *codenames):
    user.user_permissions.add(*Permission.objects.filter(codename__in=codenames))
    for cache_name in ('_perm_cache', '_user_perm_cache', '_group_perm_cache'):
        user.__dict__.pop(cache_name, None)


class DatosFarmaciaMixin:
    def crear_catalogos(self):
        self.presentacion = Presentacion.objects.create(nombre='UNIDAD', unidades_por_caja=1)
        self.medicamento = Medicamento.objects.create(
            clave='010.000.0001', descripcion='Medicamento de prueba',
            presentacion=self.presentacion, costo='12.50'
        )
        self.almacen = Almacen.objects.create(
            codigo='ALM-01', nombre='Almacén prueba', direccion='Prueba'
        )
        self.fuente = FuenteFinanciamiento.objects.create(codigo='FF-01', nombre='Fuente prueba')

    def crear_lote(self, identificador='LOT-PRUEBA', existencia=10, dias=365):
        return Lote.objects.create(
            id=identificador, medicamento=self.medicamento,
            lote_codigo=identificador, fecha_caducidad=date.today() + timedelta(days=dias),
            existencia=existencia, presentacion=self.presentacion, costo_unitario='12.50'
        )


class LoginFuncionalTests(TestCase):
    def setUp(self):
        self.usuario = UsuarioPersonalizado.objects.create_user(
            username='usuario-login',
            password='PruebaSegura123!',
            rol='FARMACIA',
        )

    def test_login_muestra_formulario_funcional_y_estado_seguro(self):
        response = self.client.get(reverse('login'), {'next': reverse('farmacia')})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'class="login-shell"')
        self.assertContains(response, 'name="username"')
        self.assertContains(response, 'name="password"')
        self.assertContains(response, 'autocomplete="off"')
        self.assertNotContains(response, 'autocomplete="current-password"')
        self.assertContains(response, 'data-manual-entry readonly')
        self.assertContains(response, 'name="csrfmiddlewaretoken"')
        self.assertContains(response, f'value="{reverse("farmacia")}"')
        self.assertContains(response, 'Acceso protegido')
        self.assertNotContains(response, 'Intento de acceso incorrecto')

    def test_login_incorrecto_no_reemite_usuario_y_muestra_error(self):
        response = self.client.post(reverse('login'), {
            'username': self.usuario.username,
            'password': 'incorrecta',
        })

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, f'value="{self.usuario.username}"')
        self.assertContains(response, 'data-clear-username="true"')
        self.assertContains(response, 'Usuario o contraseña incorrectos')

    def test_login_correcto_conserva_redireccion_segura(self):
        destino = reverse('farmacia')
        response = self.client.post(
            f'{reverse("login")}?next={destino}',
            {
                'username': self.usuario.username,
                'password': 'PruebaSegura123!',
                'next': destino,
            },
        )

        self.assertRedirects(response, destino, fetch_redirect_response=False)
        self.assertEqual(
            str(self.client.session.get('_auth_user_id')),
            str(self.usuario.pk),
        )

    def test_logout_elimina_sesion_y_login_no_reemite_credenciales(self):
        self.client.force_login(self.usuario)

        respuesta_salida = self.client.post(reverse('logout'))
        self.assertRedirects(respuesta_salida, reverse('login'), fetch_redirect_response=False)
        self.assertNotIn('_auth_user_id', self.client.session)

        respuesta_login = self.client.get(reverse('login'))
        self.assertEqual(respuesta_login.status_code, 200)
        self.assertContains(respuesta_login, 'data-clear-username="true"')
        self.assertNotContains(respuesta_login, f'value="{self.usuario.username}"')
        self.assertNotContains(respuesta_login, 'autocomplete="current-password"')
        self.assertNotContains(respuesta_login, 'name="password" value=')


class CPMCalculadoTests(DatosFarmaciaMixin, TestCase):
    def setUp(self):
        self.crear_catalogos()
        self.paciente = Paciente.objects.create(
            nombre_completo='Paciente CPM',
            curp='CPMPRUEBA123456789',
            fecha_nacimiento=date(1990, 1, 1),
        )

    def registrar_consumo(self, folio, fecha_surtido, cantidad):
        receta = Receta.objects.create(
            id_folio=folio,
            paciente=self.paciente,
            fecha_emision=fecha_surtido,
            fecha_surtido=fecha_surtido,
            estado='completa',
            origen='hospitalizacion_adultos',
        )
        return RecetaMedicamento.objects.create(
            receta=receta,
            medicamento=self.medicamento,
            cantidad_solicitada=cantidad,
            cantidad_surtida=cantidad,
        )

    def test_cpm_suma_recetas_y_colectivos_en_ventana_movil_de_tres_meses(self):
        referencia = date(2026, 9, 18)
        inicio, fin = periodo_cpm(referencia)
        self.assertEqual(inicio, date(2026, 6, 18))
        self.assertEqual(fin, referencia)

        self.registrar_consumo('REC-CPM-1', date(2026, 7, 1), 4)
        # Los colectivos completados también generan RecetaMedicamento.
        self.registrar_consumo('COL-CPM-1', date(2026, 8, 15), 3)
        self.registrar_consumo('REC-CPM-2', referencia, 3)
        self.registrar_consumo('REC-ANTIGUA', inicio, 99)

        cpm = actualizar_cpm_medicamento(self.medicamento.id, referencia)

        self.assertEqual(cpm.valor, 4)  # ceil((4 + 3 + 3) / 3)
        self.assertIsNone(cpm.actualizado_por)

    @override_settings(CORREO_FARMACIA='farmacia@example.com')
    def test_alerta_recalcula_cpm_y_compara_con_existencia_total(self):
        hoy = date.today()
        self.registrar_consumo('REC-ALERTA-CPM', hoy, 18)
        self.crear_lote(existencia=3)
        CPMMedicamento.objects.update_or_create(
            medicamento=self.medicamento,
            defaults={'valor': 1},
        )

        resultado = verificar_alertas_cpm()

        self.assertEqual(
            CPMMedicamento.objects.get(medicamento=self.medicamento).valor,
            6,
        )
        self.assertEqual(resultado, 'Alertas enviadas: 1')
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['farmacia@example.com'])
        self.assertIn('Existencia: 3 | CPM: 6 | 50.0%', mail.outbox[0].body)

    @override_settings(CORREO_FARMACIA='farmacia@example.com')
    def test_alerta_inmediata_se_envia_sin_celery(self):
        self.registrar_consumo('REC-ALERTA-INMEDIATA', date.today(), 18)
        actualizar_cpm_medicamento(self.medicamento.id)

        with self.captureOnCommitCallbacks(execute=True):
            self.crear_lote(existencia=3)

        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['farmacia@example.com'])
        self.assertIn('Stock BAJO', mail.outbox[0].subject)

    def test_estado_usa_cpm_stock_maximo_y_excedente(self):
        casos = (
            (0, 'desabasto', 0, 0.0),
            (19, 'bajo', 0, 38.0),
            (20, 'adecuado', 0, 40.0),
            (50, 'adecuado', 0, 100.0),
            (51, 'excedente', 1, 102.0),
        )
        for existencia, estado, excedente, porcentaje in casos:
            with self.subTest(existencia=existencia):
                resultado = calcular_estado_inventario(existencia, 20)
                self.assertEqual(resultado['stock_maximo'], 50)
                self.assertEqual(resultado['estado'], estado)
                self.assertEqual(resultado['excedente'], excedente)
                self.assertEqual(resultado['porcentaje'], porcentaje)

    def test_inventario_general_incluye_lotes_en_desabasto(self):
        self.crear_lote(existencia=0)
        CPMMedicamento.objects.update_or_create(
            medicamento=self.medicamento,
            defaults={'valor': 20},
        )
        admin = UsuarioPersonalizado.objects.create_superuser(
            username='admin-cpm', password='PruebaSegura123!', rol='ADMIN'
        )
        self.client.force_login(admin)

        response = self.client.get(reverse('inv_gene_f'))

        self.assertEqual(response.status_code, 200)
        item = response.context['inventario'][0]
        self.assertEqual(item['estado'], 'desabasto')
        self.assertEqual(item['stock_maximo'], 50)
        self.assertContains(response, 'Desabasto')
        self.assertContains(response, 'PDF Excedentes')
        self.assertContains(
            response, reverse('exportar_inventario_general_excedentes_pdf')
        )

    def test_reporte_de_excedentes_filtra_con_la_formula_de_stock_maximo(self):
        from .views.reporte_views import _obtener_datos_inventario_general

        self.crear_lote(existencia=51)
        CPMMedicamento.objects.update_or_create(
            medicamento=self.medicamento,
            defaults={'valor': 20},
        )
        otro = Medicamento.objects.create(
            clave='010.000.0002', descripcion='Medicamento adecuado',
            presentacion=self.presentacion, costo='10.00',
        )
        Lote.objects.create(
            id='LOT-ADECUADO', medicamento=otro, lote_codigo='LOT-ADECUADO',
            fecha_caducidad=date.today() + timedelta(days=365),
            existencia=50, presentacion=self.presentacion, costo_unitario='10.00',
        )
        CPMMedicamento.objects.update_or_create(
            medicamento=otro,
            defaults={'valor': 20},
        )

        datos = _obtener_datos_inventario_general(solo_excedentes=True)

        self.assertEqual(len(datos), 1)
        self.assertEqual(datos[0]['medicamento__id'], self.medicamento.id)
        self.assertEqual(datos[0]['stock_maximo'], 50)
        self.assertEqual(datos[0]['excedente'], 1)

    def test_pdf_general_divide_inventario_extenso_en_varias_paginas(self):
        admin = UsuarioPersonalizado.objects.create_superuser(
            username='admin-pdf-general', password='PruebaSegura123!', rol='ADMIN'
        )
        for numero in range(45):
            medicamento = Medicamento.objects.create(
                clave=f'010.999.{numero:04d}',
                descripcion=(
                    f'Medicamento de prueba {numero} con descripción extensa para '
                    'comprobar que la tabla se divide correctamente entre páginas.'
                ),
                presentacion=self.presentacion,
                costo='10.00',
            )
            Lote.objects.create(
                id=f'LOT-PDF-{numero:04d}', medicamento=medicamento,
                lote_codigo=f'LOT-PDF-{numero:04d}',
                fecha_caducidad=date.today() + timedelta(days=365),
                existencia=numero + 1, presentacion=self.presentacion,
                costo_unitario='10.00',
            )
        self.client.force_login(admin)

        response = self.client.get(reverse('exportar_inventario_general_pdf'))

        self.assertEqual(response.status_code, 200, response.content[:500])
        self.assertEqual(response['Content-Type'], 'application/pdf')
        paginas = len(re.findall(rb'/Type\s*/Page\b', response.content))
        self.assertGreaterEqual(paginas, 3)


class BalanceAntibioticosAwareTests(DatosFarmaciaMixin, TestCase):
    def setUp(self):
        self.crear_catalogos()
        self.admin = UsuarioPersonalizado.objects.create_superuser(
            username='admin-aware', password='PruebaSegura123!', rol='ADMIN'
        )
        self.paciente = Paciente.objects.create(
            nombre_completo='Paciente AWaRe',
            curp='AWAREPRUEBA1234567',
            fecha_nacimiento=date(1990, 1, 1),
        )
        self.client.force_login(self.admin)

    def crear_antibiotico(self, clave, categoria, gramos, valor_atc):
        return Medicamento.objects.create(
            clave=clave,
            descripcion=f'Antibiótico {categoria}',
            presentacion=self.presentacion,
            costo='10.00',
            es_antibiotico=True,
            codigo_atc=f'J01{clave[-2:]}',
            categoria_aware=categoria,
            gramos_por_pieza=gramos,
            valor_atc=valor_atc,
        )

    def registrar_consumo(self, folio, medicamento, cantidad):
        receta = Receta.objects.create(
            id_folio=folio,
            paciente=self.paciente,
            fecha_emision=date(2026, 7, 10),
            fecha_surtido=date(2026, 7, 10),
            estado='completa',
            origen='hospitalizacion_adultos',
            surtido_por=self.admin,
        )
        RecetaMedicamento.objects.create(
            receta=receta,
            medicamento=medicamento,
            cantidad_solicitada=cantidad,
            cantidad_surtida=cantidad,
        )

    def test_balance_suma_ddd_y_calcula_porcentaje_por_grupo(self):
        access = self.crear_antibiotico(
            '010.000.1001', 'Access', '2.0000', '0.5000'
        )
        watch = self.crear_antibiotico(
            '010.000.1002', 'Watch', '1.0000', '1.0000'
        )
        self.crear_antibiotico(
            '010.000.1003', 'Reserve', '1.0000', '1.0000'
        )
        self.registrar_consumo('REC-AWARE-1', access, 10)  # 40 DDD
        self.registrar_consumo('COL-AWARE-1', watch, 10)   # 10 DDD

        response = self.client.get(
            reverse('inventario_antibioticos'), {'mes': '2026-07'}
        )

        self.assertEqual(response.status_code, 200)
        resumen = {
            fila['categoria']: fila
            for fila in response.context['resumen_aware']
        }
        self.assertEqual(resumen['Access']['sumatoria'], 40)
        self.assertEqual(resumen['Access']['porcentaje'], 80)
        self.assertEqual(resumen['Watch']['sumatoria'], 10)
        self.assertEqual(resumen['Watch']['porcentaje'], 20)
        self.assertEqual(resumen['Reserve']['sumatoria'], 0)
        self.assertEqual(response.context['total_ddd_antibioticos'], 50)
        self.assertContains(response, 'tipo-grafica-aware')
        self.assertContains(response, 'Balance mensual de consumo AWaRe')

    def test_balance_sin_consumo_devuelve_porcentajes_en_cero(self):
        self.crear_antibiotico(
            '010.000.1004', 'Access', '1.0000', '1.0000'
        )

        response = self.client.get(
            reverse('inventario_antibioticos'), {'mes': '2026-07'}
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['total_ddd_antibioticos'], 0)
        self.assertTrue(all(
            fila['porcentaje'] == 0
            for fila in response.context['resumen_aware']
        ))

    def test_reportes_generales_incluyen_balance_y_grafica(self):
        access = self.crear_antibiotico(
            '010.000.1101', 'Access', '2.0000', '0.5000'
        )
        watch = self.crear_antibiotico(
            '010.000.1102', 'Watch', '1.0000', '1.0000'
        )
        self.registrar_consumo('REC-AWARE-EXCEL-1', access, 10)
        self.registrar_consumo('REC-AWARE-EXCEL-2', watch, 10)
        parametros = {'mes': '2026-07'}

        excel = self.client.get(
            reverse('exportar_antibioticos_excel'), parametros
        )
        self.assertEqual(excel.status_code, 200, excel.content[:500])
        workbook = load_workbook(BytesIO(excel.content), read_only=False)
        worksheet = workbook['Antibioticos']
        contenido = '\n'.join(
            str(valor)
            for fila in worksheet.iter_rows(values_only=True)
            for valor in fila
            if valor is not None
        )
        self.assertIn('BALANCE DE CONSUMO POR CLASIFICACIÓN AWaRe', contenido)
        self.assertEqual(len(worksheet._charts), 1)

        pdf = self.client.get(
            reverse('exportar_antibioticos_pdf'), parametros
        )
        self.assertEqual(pdf.status_code, 200, pdf.content[:500])
        paginas = len(re.findall(rb'/Type\s*/Page\b', pdf.content))
        self.assertGreaterEqual(paginas, 2)
        self.assertIn('Antibioticos_202607.pdf', pdf['Content-Disposition'])

    def test_pdfs_individuales_filtran_aware_y_no_incluyen_grafica(self):
        medicamentos = {
            'access': self.crear_antibiotico(
                '010.000.1201', 'Access', '1.0000', '1.0000'
            ),
            'watch': self.crear_antibiotico(
                '010.000.1202', 'Watch', '1.0000', '1.0000'
            ),
            'reserve': self.crear_antibiotico(
                '010.000.1203', 'Reserve', '1.0000', '1.0000'
            ),
        }
        for indice, medicamento in enumerate(medicamentos.values(), start=1):
            self.registrar_consumo(
                f'REC-AWARE-PDF-{indice}', medicamento, indice
            )

        nombres_url = {
            'access': 'exportar_antibioticos_access_pdf',
            'watch': 'exportar_antibioticos_watch_pdf',
            'reserve': 'exportar_antibioticos_reserve_pdf',
        }
        for categoria, nombre_url in nombres_url.items():
            with self.subTest(categoria=categoria):
                response = self.client.get(
                    reverse(nombre_url), {'mes': '2026-07'}
                )
                self.assertEqual(response.status_code, 200, response.content[:500])
                self.assertIn(
                    f'Antibioticos_{categoria.title()}_202607.pdf',
                    response['Content-Disposition'],
                )
                paginas = len(re.findall(rb'/Type\s*/Page\b', response.content))
                self.assertEqual(paginas, 1)


class PaginacionPDFTests(DatosFarmaciaMixin, TestCase):
    def setUp(self):
        self.crear_catalogos()
        self.admin = UsuarioPersonalizado.objects.create_superuser(
            username='admin-pdf-auditoria',
            password='PruebaSegura123!',
            rol='ADMIN',
        )
        self.paciente = Paciente.objects.create(
            nombre_completo='Paciente con nombre extenso para auditoría de PDF',
            curp='PDFAUDITORIA123456',
            fecha_nacimiento=date(1990, 1, 1),
        )
        self.lote = self.crear_lote(existencia=500)
        self.institucion = Institucion.objects.create(
            codigo='HOSP-PDF',
            nombre='Hospital regional con nombre extenso para auditoría',
            tipo='HOSPITAL',
            direccion='Dirección de prueba',
        )
        self.client.force_login(self.admin)

    def test_comprobante_receta_pagina_tablas_extensas(self):
        receta = Receta.objects.create(
            id_folio='REC-PDF-EXTENSA',
            paciente=self.paciente,
            fecha_emision=date.today(),
            fecha_surtido=date.today(),
            estado='parcial',
            origen='hospitalizacion_adultos',
            surtido_por=self.admin,
        )
        RecetaMedicamento.objects.bulk_create([
            RecetaMedicamento(
                receta=receta,
                medicamento=self.medicamento,
                lote=self.lote,
                cantidad_solicitada=indice,
                cantidad_surtida=indice,
            )
            for indice in range(1, 46)
        ])
        MedicamentoNoSurtido.objects.bulk_create([
            MedicamentoNoSurtido(
                receta=receta,
                medicamento_descripcion=(
                    f'Medicamento faltante {indice} con descripción extensa '
                    'para validar el ajuste dentro de la celda'
                ),
                cantidad_solicitada=indice,
                motivo='Sin stock disponible para cubrir la cantidad solicitada',
            )
            for indice in range(1, 11)
        ])

        response = self.client.get(
            reverse('descargar_comprobante', args=[receta.id])
        )

        self.assertEqual(response.status_code, 200)
        paginas = len(re.findall(rb'/Type\s*/Page\b', response.content))
        self.assertGreaterEqual(paginas, 2)

    def test_comprobante_transferencia_pagina_tablas_extensas(self):
        transferencia = SalidaTransferencia.objects.create(
            folio='TRA-PDF-EXTENSA',
            institucion_destino=self.institucion,
            autorizado_por=self.admin,
            observaciones=(
                'Observaciones extensas para verificar que el texto se ajuste '
                'correctamente y no quede fuera del área imprimible.'
            ),
        )
        DetalleSalidaTransferencia.objects.bulk_create([
            DetalleSalidaTransferencia(
                transferencia=transferencia,
                lote=self.lote,
                cantidad=indice,
                costo_unitario='12.50',
            )
            for indice in range(1, 46)
        ])
        MedicamentoNoDisponibleTransferencia.objects.bulk_create([
            MedicamentoNoDisponibleTransferencia(
                transferencia=transferencia,
                medicamento_descripcion=(
                    f'Medicamento no disponible {indice} con descripción extensa'
                ),
                cantidad_solicitada=indice,
                motivo='Inventario insuficiente para completar la transferencia',
            )
            for indice in range(1, 11)
        ])

        response = self.client.get(
            reverse('descargar_comprobante_transferencia', args=[transferencia.id])
        )

        self.assertEqual(response.status_code, 200)
        paginas = len(re.findall(rb'/Type\s*/Page\b', response.content))
        self.assertGreaterEqual(paginas, 2)

    def test_reporte_entrada_extenso_usa_horizontal_y_pagina(self):
        payload = {
            'folio': 'ENT-PDF-EXTENSA',
            'fecha': date.today().strftime('%d/%m/%Y'),
            'tipo_entrada': 'Entrada por almacén',
            'almacen_nombre': (
                'Almacén con nombre considerablemente largo para validar '
                'el ajuste del encabezado'
            ),
            'fuente_financiamiento_nombre': (
                'Fuente de financiamiento institucional con descripción extensa'
            ),
            'proceso': 'Proceso de auditoría de PDF',
            'total': 1000,
            'items': [
                {
                    'nombre': (
                        f'Medicamento {indice} con descripción extensa para '
                        'validar paginación y ajuste dentro de la celda'
                    ),
                    'lote': f'LOTE-{indice:03d}',
                    'presentacion': 'Caja con presentación extensa',
                    'cantidad': indice,
                    'precio_unitario': 10,
                    'total': indice * 10,
                }
                for indice in range(1, 46)
            ],
        }

        response = self.client.post(
            reverse('generar_reporte_pdf'),
            data=json.dumps(payload),
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 200, response.content[:500])
        paginas = len(re.findall(rb'/Type\s*/Page\b', response.content))
        self.assertGreaterEqual(paginas, 2)
        self.assertIn(b'/MediaBox [ 0 0 792 612 ]', response.content)


class SeguridadEndpointsTests(DatosFarmaciaMixin, TestCase):
    def setUp(self):
        self.crear_catalogos()
        self.lote = self.crear_lote()
        self.usuario = UsuarioPersonalizado.objects.create_user(
            username='usuario', password='PruebaSegura123!', rol='FARMACIA'
        )
        self.admin = UsuarioPersonalizado.objects.create_superuser(
            username='admin', password='PruebaSegura123!', rol='ADMIN'
        )
        self.paciente = Paciente.objects.create(
            nombre_completo='Paciente Prueba', curp='CURPPRUEBA12345678',
            fecha_nacimiento=date(1990, 1, 1)
        )

    def test_datos_de_paciente_y_lote_requieren_autenticacion(self):
        urls = [
            reverse('get_paciente_info_json', args=[self.paciente.curp]),
            reverse('get_paciente_by_name', args=[self.paciente.nombre_completo]),
            reverse('buscar_lote_json', args=[self.lote.id]),
        ]
        for url in urls:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 302)

    def test_cabeceras_y_limites_de_solicitud_protegen_las_rutas(self):
        respuesta = self.client.get(reverse('login'))
        self.assertIn("object-src 'none'", respuesta['Content-Security-Policy'])
        self.assertEqual(respuesta['Referrer-Policy'], 'same-origin')

        consulta_extensa = '/api/medicamentos/buscar/?q=' + ('a' * 2050)
        self.assertEqual(self.client.get(consulta_extensa).status_code, 414)

        cuerpo_extenso = '{"contenido":"' + ('a' * (1024 * 1024)) + '"}'
        self.assertEqual(
            self.client.post(
                reverse('guardar_entradas'), cuerpo_extenso,
                content_type='application/json',
            ).status_code,
            413,
        )

    def test_limite_de_inicio_de_sesion_frena_abuso_por_origen(self):
        cache.clear()
        for _ in range(10):
            self.client.post(reverse('login'), {'username': '', 'password': ''})
        respuesta = self.client.post(reverse('login'), {'username': '', 'password': ''})
        self.assertEqual(respuesta.status_code, 429)
        cache.clear()

    def test_carga_masiva_rechaza_archivos_no_xlsx_o_malformados(self):
        archivo_xls = SimpleUploadedFile('carga.xls', b'contenido')
        self.assertFalse(CargaMasivaForm(files={'archivo': archivo_xls}).is_valid())

        archivo_falso = SimpleUploadedFile('carga.xlsx', b'no es un zip')
        formulario = CargaMasivaForm(files={'archivo': archivo_falso})
        self.assertFalse(formulario.is_valid())
        self.assertIn('no es un Excel .xlsx válido', formulario.errors['archivo'][0])

        libro = Workbook()
        contenido = BytesIO()
        libro.save(contenido)
        archivo_valido = SimpleUploadedFile(
            'carga.xlsx', contenido.getvalue(),
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
        self.assertTrue(CargaMasivaForm(files={'archivo': archivo_valido}).is_valid())

    def test_usuario_sin_permiso_no_consulta_datos_sensibles(self):
        self.client.force_login(self.usuario)
        response = self.client.get(reverse('get_paciente_info_json', args=[self.paciente.curp]))
        self.assertEqual(response.status_code, 403)

    def test_usuario_con_permiso_puede_consultar_paciente(self):
        conceder(self.usuario, 'create_salida')
        self.client.force_login(self.usuario)
        response = self.client.get(reverse('get_paciente_info_json', args=[self.paciente.curp]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['nombre_completo'], self.paciente.nombre_completo)

    def test_variante_historica_del_grupo_farmaceutico_sigue_autorizada(self):
        self.usuario.groups.add(Group.objects.create(name='Farmaceutico'))
        conceder(self.usuario, 'view_reportes')
        self.client.force_login(self.usuario)
        self.assertEqual(self.client.get(reverse('reportes_farmacia')).status_code, 200)

    def test_eliminar_medicamento_exige_permiso(self):
        self.client.force_login(self.usuario)
        response = self.client.post(
            reverse('eliminar_medicamento'),
            data=json.dumps({'medicamento_id': self.medicamento.id}),
            content_type='application/json'
        )
        self.assertEqual(response.status_code, 403)

    def test_no_existe_registro_de_usuarios_por_api(self):
        self.assertEqual(self.client.post('/api/register/').status_code, 404)

    @override_settings(AXES_ENABLED=True)
    def test_login_api_funciona_con_axes_activo(self):
        response = APIClient().post(
            reverse('api_login'),
            {'username': self.usuario.username, 'password': 'PruebaSegura123!'},
        )

        self.assertEqual(response.status_code, 200, response.content)
        self.assertIn('access', response.data)

    def test_django_admin_y_respaldos_son_exclusivos_de_superusuarios(self):
        operador = UsuarioPersonalizado.objects.create_user(
            username='operador-administrador', password='PruebaSegura123!', rol='ADMIN'
        )
        grupo = Group.objects.create(name='Administrador')
        grupo.permissions.add(
            Permission.objects.get(
                content_type__app_label='farmacia',
                codename='view_usuariopersonalizado',
            )
        )
        operador.groups.add(grupo)

        self.client.force_login(operador)
        self.assertNotEqual(self.client.get(reverse('admin:index')).status_code, 200)
        self.assertEqual(self.client.get(reverse('panel_backups')).status_code, 403)

        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse('admin:index')).status_code, 200)
        self.assertEqual(self.client.get(reverse('panel_backups')).status_code, 200)

    def test_reportes_de_entrada_conservan_proteccion_csrf(self):
        conceder(self.usuario, 'add_entrada')
        cliente_csrf = Client(enforce_csrf_checks=True)
        cliente_csrf.force_login(self.usuario)
        response = cliente_csrf.post(
            reverse('generar_reporte_pdf'),
            data=json.dumps({'folio': 'ENT-TEST', 'items': []}),
            content_type='application/json'
        )
        self.assertEqual(response.status_code, 403)

    def test_reportes_pdf_y_excel_requieren_permiso_y_se_generan(self):
        payload = {
            'folio': 'ENT-REPORTE-1', 'fecha': date.today().isoformat(),
            'tipo_entrada': 'ALMACEN', 'items': [], 'total': 0,
        }
        self.client.force_login(self.usuario)
        self.assertEqual(
            self.client.post(
                reverse('generar_reporte_pdf'), json.dumps(payload),
                content_type='application/json'
            ).status_code,
            403,
        )
        conceder(self.usuario, 'add_entrada')
        for nombre_url, content_type in (
            ('generar_reporte_pdf', 'application/pdf'),
            ('generar_reporte_excel', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'),
        ):
            with self.subTest(nombre_url=nombre_url):
                response = self.client.post(
                    reverse(nombre_url), json.dumps(payload),
                    content_type='application/json'
                )
                self.assertEqual(response.status_code, 200, response.content)
                self.assertEqual(response['Content-Type'], content_type)

    def test_backups_solo_administrador_y_sin_path_traversal(self):
        self.client.force_login(self.usuario)
        self.assertNotEqual(self.client.get(reverse('panel_backups')).status_code, 200)

        self.client.force_login(self.admin)
        response = self.client.get(
            reverse('descargar_backup', args=['..\\requirements.txt'])
        )
        self.assertEqual(response.status_code, 404)

    def test_admin_ti_administra_catalogo_who_y_solo_consulta_evidencias(self):
        self.client.force_login(self.admin)

        respuesta = self.client.get(reverse('admin:farmacia_catalogoantibioticoswho_add'))
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'codigo_atc')

        respuesta = self.client.post(
            reverse('admin:farmacia_catalogoantibioticoswho_add'),
            {
                'codigo_atc': 'J01AA01', 'categoria_aware': 'Access',
                'valor_atc': '1.0000', 'fuente_valor_atc': 'manual',
                '_save': 'Guardar',
            },
        )
        self.assertEqual(respuesta.status_code, 302, respuesta.content)
        self.assertTrue(CatalogoAntibioticosWHO.objects.filter(codigo_atc='J01AA01').exists())

        solo_lectura = (
            'farmacia_salidatransferencia',
            'farmacia_detallesalidatransferencia',
            'farmacia_medicamentonodisponibletransferencia',
            'axes_accessattempt',
            'axes_accessfailurelog',
            'axes_accesslog',
        )
        for etiqueta in solo_lectura:
            with self.subTest(modelo=etiqueta):
                self.assertEqual(
                    self.client.get(reverse(f'admin:{etiqueta}_changelist')).status_code,
                    200,
                )
                self.assertEqual(
                    self.client.get(reverse(f'admin:{etiqueta}_add')).status_code,
                    403,
                )


class FlujosInventarioTests(DatosFarmaciaMixin, TestCase):
    def setUp(self):
        self.crear_catalogos()
        self.usuario = UsuarioPersonalizado.objects.create_user(
            username='farmaceutico', password='PruebaSegura123!', rol='FARMACIA'
        )

    def test_servicio_descuenta_y_rechaza_stock_insuficiente(self):
        lote = self.crear_lote(existencia=10)
        with transaction.atomic():
            descontar_lotes({lote.id: 4})
        lote.refresh_from_db()
        self.assertEqual(lote.existencia, 6)
        with self.assertRaises(ValidationError):
            with transaction.atomic():
                descontar_lotes({lote.id: 7})
        lote.refresh_from_db()
        self.assertEqual(lote.existencia, 6)

    def test_surtido_fefo_usa_primero_el_lote_mas_proximo(self):
        primero = self.crear_lote('LOT-CERCANO', existencia=3, dias=30)
        segundo = self.crear_lote('LOT-LEJANO', existencia=10, dias=300)
        with transaction.atomic():
            lote_representativo, costo, asignaciones = surtir_fefo(self.medicamento.id, 5)
        primero.refresh_from_db()
        segundo.refresh_from_db()
        self.assertEqual(lote_representativo, primero)
        self.assertEqual((primero.existencia, segundo.existencia), (0, 8))
        self.assertEqual(sum(a['cantidad'] for a in asignaciones), 5)
        self.assertEqual(costo, primero.costo_unitario * 5)

    def test_folios_automaticos_son_unicos_y_consecutivos(self):
        base = {
            'tipo_entrada': 'ALMACEN', 'almacen': self.almacen,
            'fuente_financiamiento': self.fuente, 'proceso': 'Compra',
            'recibido_por': self.usuario,
        }
        primera = Entrada.objects.create(**base)
        segunda = Entrada.objects.create(**base)
        self.assertNotEqual(primera.folio, segunda.folio)
        self.assertTrue(primera.folio.endswith('-0001'))
        self.assertTrue(segunda.folio.endswith('-0002'))
        self.assertEqual(
            FolioConsecutivo.objects.get(tipo='ENT').ultimo_numero,
            2,
        )

    def test_base_de_datos_impide_existencia_negativa(self):
        lote = self.crear_lote(existencia=1)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Lote.objects.filter(pk=lote.pk).update(existencia=-1)

    def test_entrada_usa_al_usuario_autenticado_como_responsable(self):
        conceder(self.usuario, 'add_entrada')
        otro = UsuarioPersonalizado.objects.create_user(
            username='otro', password='PruebaSegura123!', rol='FARMACIA'
        )
        self.client.force_login(self.usuario)
        payload = {
            'folio': 'ENT-PRUEBA-0001', 'fecha': date.today().isoformat(),
            'tipo_entrada': 'ALMACEN', 'almacen': self.almacen.id,
            'fuente_financiamiento': self.fuente.id, 'proceso': 'Compra',
            'recibido_por': otro.id,
            'detalles': [{
                'medicamento_id': self.medicamento.id, 'lote': 'ENT-L001',
                'caducidad': (date.today() + timedelta(days=300)).isoformat(),
                'cantidad': 5, 'precio_unitario': '12.50',
                'presentacion_id': self.presentacion.id,
            }],
        }
        response = self.client.post(
            reverse('guardar_entradas'), data=json.dumps(payload),
            content_type='application/json'
        )
        self.assertEqual(response.status_code, 200, response.content)
        entrada = Entrada.objects.get(folio='ENT-PRUEBA-0001')
        self.assertEqual(entrada.recibido_por, self.usuario)
        self.assertEqual(DetalleEntrada.objects.filter(entrada=entrada).count(), 1)

    def test_salida_registra_receta_y_descuenta_stock(self):
        conceder(self.usuario, 'create_salida')
        lote = self.crear_lote(existencia=10)
        self.client.force_login(self.usuario)
        response = self.client.post(reverse('registrar_salida'), {
            'paciente_curp': 'SALIPRUEBA12345678', 'paciente_nombre': 'Paciente Salida',
            'paciente_nacimiento': '1990-01-01', 'receta_origen': 'urgencias',
            'receta_folio': 'REC-PRUEBA-0001', 'item_lote_0': lote.id,
            'item_cantidad_0': '4',
        })
        self.assertEqual(response.status_code, 200, response.content)
        lote.refresh_from_db()
        self.assertEqual(lote.existencia, 6)
        receta = Receta.objects.get(id_folio='REC-PRUEBA-0001')
        self.assertEqual(receta.estado, 'completa')
        self.assertEqual(receta.medicamentos_no_surtidos.count(), 0)

    def test_salida_parcial_guarda_faltante_asociado_a_la_receta(self):
        conceder(self.usuario, 'create_salida')
        lote = self.crear_lote(existencia=10)
        self.client.force_login(self.usuario)

        response = self.client.post(reverse('registrar_salida'), {
            'paciente_curp': 'PARCPRUEBA12345678',
            'paciente_nombre': 'Paciente Parcial',
            'paciente_nacimiento': '1990-01-01',
            'receta_origen': 'urgencias',
            'receta_folio': 'REC-PARCIAL-0001',
            'item_lote_0': lote.id,
            'item_cantidad_0': '4',
            'faltante_desc_0': 'Medicamento sin existencia',
            'faltante_cant_0': '7',
            'faltante_motivo_0': 'Sin stock disponible',
        })

        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()['estado'], 'parcial')
        receta = Receta.objects.get(id_folio='REC-PARCIAL-0001')
        self.assertEqual(receta.estado, 'parcial')
        self.assertEqual(receta.recetamedicamento_set.count(), 1)
        faltante = receta.medicamentos_no_surtidos.get()
        self.assertEqual(faltante.medicamento_descripcion, 'Medicamento sin existencia')
        self.assertEqual(faltante.cantidad_solicitada, 7)
        self.assertEqual(faltante.motivo, 'Sin stock disponible')
        self.assertEqual(faltante.registrado_por, self.usuario)

    def test_salida_no_surtida_conserva_todos_los_faltantes_en_su_receta(self):
        conceder(self.usuario, 'create_salida')
        self.client.force_login(self.usuario)

        response = self.client.post(reverse('registrar_salida'), {
            'paciente_curp': 'NOSUPRUEBA1234567',
            'paciente_nombre': 'Paciente No Surtido',
            'paciente_nacimiento': '1990-01-01',
            'receta_origen': 'consulta_externa',
            'receta_folio': 'REC-NOSURT-0001',
            'faltante_desc_0': 'Medicamento A',
            'faltante_cant_0': '2',
            'faltante_motivo_0': 'Sin stock disponible',
            'faltante_desc_1': 'Medicamento B',
            'faltante_cant_1': '3',
            'faltante_motivo_1': 'Medicamento no existe en inventario',
        })

        self.assertEqual(response.status_code, 200, response.content)
        receta = Receta.objects.get(id_folio='REC-NOSURT-0001')
        self.assertEqual(receta.estado, 'no_surtida')
        self.assertEqual(receta.recetamedicamento_set.count(), 0)
        self.assertEqual(receta.medicamentos_no_surtidos.count(), 2)

    def test_faltante_invalido_no_descuenta_stock_ni_crea_receta(self):
        conceder(self.usuario, 'create_salida')
        lote = self.crear_lote(existencia=10)
        self.client.force_login(self.usuario)

        response = self.client.post(reverse('registrar_salida'), {
            'paciente_curp': 'INVAPRUEBA12345678',
            'paciente_nombre': 'Paciente Inválido',
            'paciente_nacimiento': '1990-01-01',
            'receta_origen': 'urgencias',
            'receta_folio': 'REC-INVALIDA-001',
            'item_lote_0': lote.id,
            'item_cantidad_0': '4',
            'faltante_desc_0': 'Medicamento inválido',
            'faltante_cant_0': '0',
            'faltante_motivo_0': 'Sin stock disponible',
        })

        self.assertEqual(response.status_code, 400, response.content)
        lote.refresh_from_db()
        self.assertEqual(lote.existencia, 10)
        self.assertFalse(Receta.objects.filter(id_folio='REC-INVALIDA-001').exists())
        self.assertEqual(MedicamentoNoSurtido.objects.count(), 0)

    def test_transferencia_descuenta_y_registra_detalle(self):
        conceder(self.usuario, 'create_transferencia')
        lote = self.crear_lote(existencia=8)
        institucion = Institucion.objects.create(
            codigo='INST-01', nombre='Institución destino', tipo='HOSPITAL'
        )
        self.client.force_login(self.usuario)
        response = self.client.post(reverse('registrar_salida_transferencia'), {
            'institucion_destino': institucion.id, 'item_lote_0': lote.id,
            'item_cantidad_0': '3',
        })
        self.assertEqual(response.status_code, 200, response.content)
        lote.refresh_from_db()
        self.assertEqual(lote.existencia, 5)
        self.assertEqual(DetalleSalidaTransferencia.objects.count(), 1)

    def test_carga_masiva_exige_permiso_de_subida_y_procesa_excel(self):
        def crear_archivo():
            wb = Workbook()
            ws = wb.active
            ws.append(['clave', 'descripcion', 'lote', 'cantidad', 'precio', 'caducidad',
                       'origen', 'contrato', 'fuente_financiamiento'])
            ws.append(['010.000.0099', 'Medicamento carga masiva', 'MAS-001', 5, 10,
                       date.today() + timedelta(days=400), 'ALMACEN', 'CONT-1', 'FEDERAL'])
            archivo = BytesIO()
            wb.save(archivo)
            archivo.seek(0)
            archivo.name = 'carga.xlsx'
            return archivo

        self.client.force_login(self.usuario)
        self.assertEqual(
            self.client.post(reverse('procesar_carga_masiva'), {'archivo': crear_archivo()}).status_code,
            403
        )
        conceder(self.usuario, 'upload_carga_masiva')
        response = self.client.post(
            reverse('procesar_carga_masiva'), {'archivo': crear_archivo()}
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertTrue(Medicamento.objects.filter(clave='010.000.0099').exists())


class RegistroRecetasReportesTests(DatosFarmaciaMixin, TestCase):
    def setUp(self):
        self.crear_catalogos()
        self.lote = self.crear_lote(existencia=20)
        self.admin = UsuarioPersonalizado.objects.create_superuser(
            username='admin-reportes-recetas',
            password='PruebaSegura123!',
            rol='ADMIN',
            first_name='Ana',
            last_name='Farmacia',
        )
        self.paciente = Paciente.objects.create(
            nombre_completo='Paciente Reporte',
            curp='REPOPRUEBA12345678',
            fecha_nacimiento=date(1990, 1, 1),
        )
        self.client.force_login(self.admin)

    def crear_receta(self, folio, estado):
        return Receta.objects.create(
            id_folio=folio,
            paciente=self.paciente,
            fecha_emision=date.today(),
            fecha_surtido=date.today(),
            estado=estado,
            origen='urgencias',
            surtido_por=self.admin,
        )

    def test_api_agrupa_surtidos_y_faltantes_por_receta(self):
        receta = self.crear_receta('REC-REPORTE-0001', 'parcial')
        RecetaMedicamento.objects.create(
            receta=receta,
            medicamento=self.medicamento,
            lote=self.lote,
            cantidad_solicitada=4,
            cantidad_surtida=4,
        )
        MedicamentoNoSurtido.objects.create(
            receta=receta,
            medicamento_descripcion='Medicamento faltante',
            cantidad_solicitada=2,
            motivo='Sin stock disponible',
            registrado_por=self.admin,
        )

        response = self.client.get(reverse('api_registro_recetas'), {
            'fecha_inicio': date.today().isoformat(),
            'fecha_fin': date.today().isoformat(),
        })

        self.assertEqual(response.status_code, 200, response.content)
        payload = response.json()
        self.assertEqual(payload['total_recetas'], 1)
        self.assertEqual(payload['total_renglones'], 2)
        self.assertEqual(payload['data'][0]['folio'], receta.id_folio)
        self.assertEqual(payload['data'][0]['estado'], 'parcial')
        self.assertEqual(
            [item['tipo'] for item in payload['data'][0]['medicamentos']],
            ['surtido', 'no_surtido'],
        )
        self.assertEqual(
            payload['data'][0]['medicamentos'][1]['motivo'],
            'Sin stock disponible',
        )

    def test_api_filtra_estado_y_excluye_colectivos(self):
        self.crear_receta('REC-COMPLETA-001', 'completa')
        parcial = self.crear_receta('REC-PARCIAL-002', 'parcial')
        MedicamentoNoSurtido.objects.create(
            receta=parcial,
            medicamento_descripcion='Medicamento pendiente',
            cantidad_solicitada=1,
            motivo='Sin stock disponible',
        )
        colectivo = self.crear_receta('COL-20260918-0001', 'parcial')
        MedicamentoNoSurtido.objects.create(
            receta=colectivo,
            medicamento_descripcion='Faltante colectivo',
            cantidad_solicitada=1,
            motivo='Sin stock disponible',
        )

        response = self.client.get(reverse('api_registro_recetas'), {
            'fecha_inicio': date.today().isoformat(),
            'fecha_fin': date.today().isoformat(),
            'estado': 'parcial',
        })

        self.assertEqual(response.status_code, 200, response.content)
        folios = [receta['folio'] for receta in response.json()['data']]
        self.assertEqual(folios, ['REC-PARCIAL-002'])

    def test_api_rechaza_filtro_de_estado_invalido(self):
        response = self.client.get(reverse('api_registro_recetas'), {
            'estado': 'estado-inexistente',
        })

        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.json()['success'])

    def test_exportaciones_respetan_el_filtro_de_estado(self):
        completa = self.crear_receta('REC-EXPORT-COMP', 'completa')
        parcial = self.crear_receta('REC-EXPORT-PARC', 'parcial')
        for receta in (completa, parcial):
            RecetaMedicamento.objects.create(
                receta=receta,
                medicamento=self.medicamento,
                lote=self.lote,
                cantidad_solicitada=2,
                cantidad_surtida=2,
            )
        MedicamentoNoSurtido.objects.create(
            receta=parcial,
            medicamento_descripcion='Medicamento pendiente para exportar',
            cantidad_solicitada=3,
            motivo='Sin stock disponible',
        )
        parametros = {
            'fecha_inicio': date.today().isoformat(),
            'fecha_fin': date.today().isoformat(),
            'estado': 'parcial',
        }

        excel = self.client.get(reverse('exportar_registro_recetas_excel'), parametros)
        self.assertEqual(excel.status_code, 200, excel.content[:500])
        self.assertEqual(
            excel['Content-Type'],
            'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
        workbook = load_workbook(BytesIO(excel.content), read_only=True)
        worksheet = workbook['Registro de Recetas']
        contenido = '\n'.join(
            str(valor)
            for fila in worksheet.iter_rows(values_only=True)
            for valor in fila
            if valor is not None
        )
        self.assertIn('REC-EXPORT-PARC', contenido)
        self.assertIn('Medicamento pendiente para exportar', contenido)
        self.assertNotIn('REC-EXPORT-COMP', contenido)

        pdf = self.client.get(reverse('exportar_registro_recetas_pdf'), parametros)
        self.assertEqual(pdf.status_code, 200, pdf.content[:500])
        self.assertEqual(pdf['Content-Type'], 'application/pdf')
        self.assertTrue(pdf.content.startswith(b'%PDF'))
        self.assertIn('Registro_Recetas_parcial_', pdf['Content-Disposition'])


class PerfilesYContrasenasTests(TestCase):
    def crear_usuario(self, rol, username):
        usuario = UsuarioPersonalizado.objects.create_user(
            username=username,
            password='TemporalSegura123!',
            rol=rol,
        )
        sincronizar_perfil(usuario)
        return usuario

    def test_cada_perfil_recibe_solo_el_grupo_y_permisos_definidos(self):
        for rol, configuracion in PERFILES.items():
            with self.subTest(rol=rol):
                usuario = self.crear_usuario(rol, f'perfil-{rol.lower()}')
                self.assertEqual(
                    list(usuario.groups.values_list('name', flat=True)),
                    [configuracion['grupo']],
                )
                permisos = usuario.get_all_permissions()
                self.assertEqual(permisos, configuracion['permisos'])

    def test_contrasena_temporal_bloquea_modulos_hasta_ser_reemplazada(self):
        usuario = self.crear_usuario('FARMACIA', 'temporal')
        usuario.requiere_cambio_contrasena = True
        usuario.save(update_fields=['requiere_cambio_contrasena'])

        self.client.force_login(usuario)
        response = self.client.get(reverse('principal'))
        self.assertRedirects(response, reverse('cambiar_contrasena_obligatoria'))

        response = self.client.post(reverse('cambiar_contrasena_obligatoria'), {
            'new_password1': 'PersonalSegura456!',
            'new_password2': 'PersonalSegura456!',
        })
        self.assertRedirects(response, reverse('principal'))
        usuario.refresh_from_db()
        self.assertFalse(usuario.requiere_cambio_contrasena)
        self.assertTrue(usuario.check_password('PersonalSegura456!'))

    def test_api_no_entrega_token_mientras_exista_contrasena_temporal(self):
        usuario = self.crear_usuario('FARMACIA', 'temporal-api')
        usuario.requiere_cambio_contrasena = True
        usuario.save(update_fields=['requiere_cambio_contrasena'])

        response = APIClient().post(reverse('api_login'), {
            'username': usuario.username,
            'password': 'TemporalSegura123!',
        })
        self.assertEqual(response.status_code, 403)
        self.assertTrue(response.data['password_change_required'])

    def test_alta_desde_admin_asigna_perfil_y_exige_cambio_de_contrasena(self):
        ti = UsuarioPersonalizado.objects.create_superuser(
            username='ti-admin', password='TemporalSegura123!', rol='PENDIENTE'
        )
        grupo_base = Group.objects.get(name='Enfermero/a')
        self.client.force_login(ti)
        response = self.client.post(
            reverse('admin:farmacia_usuariopersonalizado_add'),
            {
                'username': 'usuario-nuevo',
                'password1': 'TemporalSegura123!',
                'password2': 'TemporalSegura123!',
                'groups': [str(grupo_base.pk)],
                'is_active': 'on',
                '_save': 'Guardar',
            },
        )
        self.assertEqual(response.status_code, 302, response.content)
        usuario = UsuarioPersonalizado.objects.get(username='usuario-nuevo')
        self.assertTrue(usuario.requiere_cambio_contrasena)
        self.assertEqual(usuario.rol, 'ENFERMERIA')
        self.assertEqual(list(usuario.groups.values_list('name', flat=True)), ['Enfermero/a'])

    def test_ti_restablece_contrasena_temporal_sin_editar_el_hash(self):
        ti = UsuarioPersonalizado.objects.create_superuser(
            username='ti-restablece', password='PruebaSegura123!', rol='PENDIENTE'
        )
        usuario = self.crear_usuario('FARMACIA', 'usuario-sin-acceso')
        self.client.force_login(ti)

        url_edicion = reverse('admin:farmacia_usuariopersonalizado_change', args=[usuario.pk])
        respuesta = self.client.get(url_edicion)
        self.assertContains(respuesta, '../password/')
        self.assertNotContains(respuesta, 'value="TemporalSegura123!"')

        respuesta = self.client.post(f'{url_edicion}password/', {
            'password1': 'NuevaTemporal456!',
            'password2': 'NuevaTemporal456!',
        })
        self.assertEqual(respuesta.status_code, 302, respuesta.content)

        usuario.refresh_from_db()
        self.assertTrue(usuario.check_password('NuevaTemporal456!'))
        self.assertFalse(usuario.check_password('TemporalSegura123!'))
        self.assertTrue(usuario.requiere_cambio_contrasena)

    def test_admin_muestra_origen_de_permisos_y_excepciones_por_grupo(self):
        ti = UsuarioPersonalizado.objects.create_superuser(
            username='ti-detalle', password='TemporalSegura123!', rol='PENDIENTE'
        )
        grupo_base = Group.objects.get(name='Enfermero/a')
        permiso = Permission.objects.get(
            content_type__app_label='farmacia', codename='export_reportes'
        )
        excepcion = Group.objects.create(name='Exportación temporal de reportes')
        excepcion.permissions.add(permiso)
        ConfiguracionGrupoAcceso.objects.create(
            grupo=excepcion,
            tipo=ConfiguracionGrupoAcceso.Tipo.EXCEPCION,
            descripcion='Autorización temporal para exportar reportes de enfermería.',
        )
        usuario = UsuarioPersonalizado.objects.create_user(
            username='con-excepcion', password='TemporalSegura123!', rol='PENDIENTE',
        )
        usuario.groups.add(grupo_base, excepcion)
        usuario.rol = 'ENFERMERIA'
        usuario.save(update_fields=['rol'])

        self.client.force_login(ti)
        response = self.client.get(
            reverse('admin:farmacia_usuariopersonalizado_change', args=[usuario.pk])
        )
        self.assertContains(response, 'Permisos efectivos y origen')
        self.assertContains(response, 'Exportación temporal de reportes')
        self.assertContains(response, 'Farmacia — Puede exportar reportes a Excel/PDF')

    def test_matriz_de_acceso_no_permite_cruzar_modulos(self):
        jefe_farmacia = self.crear_usuario('JEFE_FARMACIA', 'jefe-farmacia')
        jefe_enfermeria = self.crear_usuario('JEFE_ENFERMERIA', 'jefe-enfermeria')
        farmaceutico = self.crear_usuario('FARMACIA', 'farmaceutico')
        enfermero = self.crear_usuario('ENFERMERIA', 'enfermero')
        medico = self.crear_usuario('MEDICO', 'medico')

        self.client.force_login(jefe_farmacia)
        self.assertEqual(self.client.get(reverse('entrada_medicamentos')).status_code, 200)
        self.assertEqual(self.client.get(reverse('lista_colectivos_farmacia')).status_code, 200)

        self.client.force_login(jefe_enfermeria)
        self.assertEqual(self.client.get(reverse('inv_gene_f')).status_code, 200)
        self.assertEqual(self.client.get(reverse('inventario_antibioticos')).status_code, 200)
        self.assertEqual(self.client.get(reverse('farmacia')).status_code, 403)

        self.client.force_login(farmaceutico)
        self.assertEqual(self.client.get(reverse('enfermeria_principal')).status_code, 403)
        self.assertEqual(self.client.get(reverse('farmacia_g')).status_code, 200)

        self.client.force_login(enfermero)
        self.assertEqual(self.client.get(reverse('inv_gene_f')).status_code, 200)
        self.assertEqual(self.client.get(reverse('farmacia')).status_code, 403)

        self.client.force_login(medico)
        respuesta = self.client.get(reverse('inv_gene_f'))
        self.assertEqual(respuesta.status_code, 200)
        self.assertNotContains(respuesta, 'Exportar')
        self.assertNotContains(respuesta, 'Eliminar medicamento')
        self.assertEqual(self.client.get(reverse('inventario_general_pagina')).status_code, 200)
        self.assertEqual(self.client.get(reverse('farmacia')).status_code, 403)
        self.assertEqual(self.client.get(reverse('farmacia_g')).status_code, 403)
        self.assertEqual(self.client.get(reverse('inventario_antibioticos')).status_code, 200)
        self.assertEqual(self.client.get(reverse('alertas')).status_code, 403)
        self.assertEqual(self.client.get(reverse('reportes_farmacia')).status_code, 403)
        self.assertEqual(
            self.client.get(reverse('exportar_inventario_general_excel')).status_code,
            403,
        )

    def test_inicio_muestra_solo_las_opciones_visibles_por_perfil(self):
        casos = (
            ('JEFE_FARMACIA', 'ui-jefe-farmacia', ('Farmacia', 'Inventario general', 'Inventario de antibióticos'), ('Enfermería',)),
            ('JEFE_ENFERMERIA', 'ui-jefe-enfermeria', ('Enfermería', 'Inventario general', 'Inventario de antibióticos'), ('Farmacia',)),
            ('FARMACIA', 'ui-farmaceutico', ('Farmacia', 'Inventario general', 'Inventario de antibióticos'), ('Enfermería',)),
            ('ENFERMERIA', 'ui-enfermero', ('Enfermería', 'Inventario general', 'Inventario de antibióticos'), ('Farmacia',)),
            ('MEDICO', 'ui-medico', ('Inventario general', 'Inventario de antibióticos'), ('Farmacia', 'Enfermería')),
        )

        for rol, username, visibles, ocultos in casos:
            with self.subTest(rol=rol):
                self.client.force_login(self.crear_usuario(rol, username))
                respuesta = self.client.get(reverse('principal'))
                self.assertEqual(respuesta.status_code, 200)
                for etiqueta in visibles:
                    self.assertContains(respuesta, etiqueta)
                for etiqueta in ocultos:
                    self.assertNotContains(respuesta, etiqueta)

    def test_enfermero_y_medico_no_ven_indicadores_exclusivos_de_farmacia(self):
        for rol, username in (
            ('ENFERMERIA', 'consulta-enfermero'),
            ('MEDICO', 'consulta-medico'),
        ):
            with self.subTest(rol=rol):
                self.client.force_login(self.crear_usuario(rol, username))

                general = self.client.get(reverse('inv_gene_f'))
                self.assertEqual(general.status_code, 200)
                self.assertNotContains(general, 'CPM')
                self.assertNotContains(general, 'Estado Stock')
                self.assertNotContains(general, 'Stock Adecuado')

                antibioticos = self.client.get(reverse('inventario_antibioticos'))
                self.assertEqual(antibioticos.status_code, 200)
                self.assertNotContains(antibioticos, 'Gramos/Pieza')
                self.assertNotContains(antibioticos, 'Consumo Total')
                self.assertNotContains(antibioticos, 'Valor ATC')
                self.assertNotContains(antibioticos, 'DDD/ATC')
                self.assertNotContains(antibioticos, 'Balance mensual de consumo')


class PruebasLiberacionAccesoTests(DatosFarmaciaMixin, TestCase):
    """Contrato de liberación: los perfiles no deben poder cruzar sus alcances."""

    def setUp(self):
        cache.clear()
        self.crear_catalogos()
        self.lote = self.crear_lote()
        self.jefe_farmacia = self._crear_usuario('JEFE_FARMACIA', 'p3-jefe-farmacia')
        self.jefe_enfermeria = self._crear_usuario('JEFE_ENFERMERIA', 'p3-jefe-enfermeria')
        self.farmaceutico = self._crear_usuario('FARMACIA', 'p3-farmaceutico')
        self.enfermero = self._crear_usuario('ENFERMERIA', 'p3-enfermero')
        self.paciente = Paciente.objects.create(
            nombre_completo='Paciente P3', curp='P3PRUEBA1234567890',
            fecha_nacimiento=date(1990, 1, 1),
        )
        from enfermeria.models import Colectivo, Servicio
        self.servicio, _ = Servicio.objects.get_or_create(nombre='Urgencias')
        self.colectivo = Colectivo.objects.create(
            tipo_colectivo='PACIENTE', paciente=self.paciente, numero_cama='P3-01',
            servicio=self.servicio, enfermero_solicitante=self.jefe_enfermeria,
            estado='PENDIENTE',
        )

    @staticmethod
    def _crear_usuario(rol, username):
        usuario = UsuarioPersonalizado.objects.create_user(
            username=username, password='PruebaSegura123!', rol=rol,
        )
        sincronizar_perfil(usuario)
        return usuario

    def test_matriz_de_rutas_operativas_por_perfil(self):
        matriz = (
            (
                self.jefe_farmacia,
                {
                    'lista_colectivos_farmacia': 200,
                    'farmacia_g': 200,
                    'entrada_medicamentos': 200,
                    'carga_masiva': 200,
                    'enfermeria_principal': 403,
                    'panel_backups': 403,
                },
            ),
            (
                self.jefe_enfermeria,
                {
                    'inv_gene_f': 200,
                    'inventario_antibioticos': 200,
                    'crear_colectivo': 200,
                    'farmacia': 403,
                    'lista_colectivos_farmacia': 403,
                    'panel_backups': 403,
                },
            ),
            (
                self.farmaceutico,
                {
                    'farmacia': 200,
                    'entrada_medicamentos': 200,
                    'registro_medicamento': 200,
                    'editar_lote': 200,
                    'carga_masiva': 403,
                    'enfermeria_principal': 403,
                },
            ),
            (
                self.enfermero,
                {
                    'inv_gene_f': 200,
                    'inventario_antibioticos': 200,
                    'crear_colectivo': 200,
                    'farmacia': 403,
                    'entrada_medicamentos': 403,
                    'reportes_farmacia': 403,
                },
            ),
        )
        argumentos = {'editar_lote': [self.lote.id]}

        for usuario, expectativas in matriz:
            with self.subTest(usuario=usuario.username):
                self.client.force_login(usuario)
                for nombre_url, estado_esperado in expectativas.items():
                    with self.subTest(ruta=nombre_url):
                        respuesta = self.client.get(
                            reverse(nombre_url, args=argumentos.get(nombre_url, []))
                        )
                        self.assertEqual(respuesta.status_code, estado_esperado)

    def test_solo_jefatura_enfermeria_puede_cancelar_un_colectivo(self):
        self.client.force_login(self.enfermero)
        respuesta = self.client.post(
            reverse('cancelar_colectivo', args=[self.colectivo.id])
        )
        self.assertEqual(respuesta.status_code, 403)
        self.colectivo.refresh_from_db()
        self.assertEqual(self.colectivo.estado, 'PENDIENTE')

        self.client.force_login(self.jefe_enfermeria)
        respuesta = self.client.post(
            reverse('cancelar_colectivo', args=[self.colectivo.id])
        )
        self.assertRedirects(
            respuesta, reverse('lista_colectivos_enfermeria'),
            fetch_redirect_response=False,
        )
        self.colectivo.refresh_from_db()
        self.assertEqual(self.colectivo.estado, 'CANCELADO')

    def test_acciones_de_cambio_rechazan_metodos_no_permitidos(self):
        self.client.force_login(self.farmaceutico)
        self.assertEqual(
            self.client.get(reverse('eliminar_medicamento')).status_code,
            405,
        )
        self.assertEqual(
            self.client.get(reverse('guardar_entradas')).status_code,
            405,
        )
        self.assertTrue(Medicamento.objects.filter(pk=self.medicamento.pk).exists())

    def test_sesion_autenticada_tiene_ventana_de_inactividad_de_veinte_minutos(self):
        self.client.force_login(self.farmaceutico)
        self.assertEqual(self.client.session.get_expiry_age(), 20 * 60)

    def test_rutas_historicas_de_administracion_de_usuarios_no_existen(self):
        self.client.force_login(self.jefe_farmacia)
        for ruta in ('/admin-usuarios/', '/admin-grupos/', '/api/register/'):
            with self.subTest(ruta=ruta):
                self.assertEqual(self.client.get(ruta).status_code, 404)


class AdministracionHistoricaSoloLecturaTests(TestCase):
    def setUp(self):
        self.admin = UsuarioPersonalizado.objects.create_superuser(
            username='ti-historicos', password='PruebaSegura123!'
        )
        self.client.force_login(self.admin)

    def test_registros_historicos_solo_se_consultan_desde_admin(self):
        modelos = (
            Bitacora, Colectivo, ColectivoMedicamento, Entrada, DetalleEntrada,
            MedicamentoNoSurtido, SalidaTransferencia,
            DetalleSalidaTransferencia, MedicamentoNoDisponibleTransferencia,
        )
        for modelo in modelos:
            with self.subTest(modelo=modelo._meta.label):
                administrador = admin.site._registry[modelo]
                self.assertFalse(administrador.has_add_permission(None))
                self.assertFalse(administrador.has_change_permission(None))
                self.assertFalse(administrador.has_delete_permission(None))

    def test_listados_historicos_abren_para_ti(self):
        for ruta in (
            '/admin/auditoria/bitacora/',
            '/admin/enfermeria/colectivo/',
            '/admin/enfermeria/colectivomedicamento/',
            '/admin/farmacia/entrada/',
            '/admin/farmacia/detalleentrada/',
            '/admin/farmacia/medicamentonosurtido/',
            '/admin/farmacia/salidatransferencia/',
            '/admin/farmacia/medicamentonodisponibletransferencia/',
        ):
            with self.subTest(ruta=ruta):
                self.assertEqual(self.client.get(ruta).status_code, 200)


class BackupsVerificablesTests(TestCase):
    def setUp(self):
        self.admin = UsuarioPersonalizado.objects.create_superuser(
            username='ti-backups', password='PruebaSegura123!'
        )
        self.client.force_login(self.admin)

    def test_importacion_externa_esta_deshabilitada(self):
        respuesta = self.client.post(
            reverse('subir_backup'),
            {'archivo_backup': SimpleUploadedFile('externo.sql', b'SELECT 1;')},
        )

        self.assertEqual(respuesta.status_code, 410)
        self.assertIn('deshabilitada', respuesta.json()['error'])

    def test_panel_muestra_historial_de_operaciones(self):
        TrabajoRespaldo.objects.create(
            tipo=TrabajoRespaldo.Tipo.CREAR,
            estado=TrabajoRespaldo.Estado.COMPLETADO,
            progreso=100,
            etapa='Operación completada',
        )

        respuesta = self.client.get(reverse('panel_backups'))

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'Historial de operaciones')
        self.assertContains(respuesta, 'Crear copia')

    @override_settings(BACKUP_REMOTE_REQUIRED=True)
    def test_repositorio_externo_obligatorio_reporta_fallo_sin_perder_copia_local(self):
        datos = {
            'database': 'backup_local.sql.gz', 'media': 'media_local.tar.gz',
            'manifest': 'backup_local.manifest.json', 'size_bytes': 10,
            'replica': {'configurada': False, 'correcta': False, 'detalle': 'Sin repositorio externo configurado.'},
        }
        with patch('farmacia.views.backup_views._crear_respaldo', return_value=datos):
            respuesta = self.client.post(reverse('crear_backup'))
            self.assertEqual(respuesta.status_code, 202)
            trabajo = backup_views.procesar_siguiente_trabajo_respaldo()

        self.assertEqual(trabajo.estado, TrabajoRespaldo.Estado.ERROR)
        self.assertIn('réplica externa', trabajo.error)

    def test_restauracion_verificada_prepara_media_y_ejecuta_la_copia(self):
        nombre_bd = 'backup_20261001T120000000000.sql.gz'
        manifiesto = {'media': {'archivo': 'media_20261001T120000000000.tar.gz'}}
        with patch('farmacia.views.backup_views._carga_manifiesto', return_value=(manifiesto, object(), object())), \
             patch('farmacia.views.backup_views._preparar_media_para_restauracion', return_value=(object(), object())), \
             patch('farmacia.views.backup_views._crear_respaldo', return_value={
                 'database': 'backup_emergencia.sql.gz',
                 'media': 'media_emergencia.tar.gz',
                 'manifest': 'backup_emergencia.manifest.json',
                 'size_bytes': 10,
                 'replica': {'configurada': False, 'correcta': False, 'detalle': 'Sin repositorio externo configurado.'},
             }), \
             patch('farmacia.views.backup_views._restaurar_base_datos', return_value=3) as restaurar_bd, \
             patch('farmacia.views.backup_views._activar_media_restaurada') as activar_media:
            respuesta = self.client.post(reverse('restaurar_backup'), {'filename': nombre_bd})
            self.assertEqual(respuesta.status_code, 202, respuesta.content)
            trabajo = backup_views.procesar_siguiente_trabajo_respaldo()

        self.assertEqual(trabajo.estado, TrabajoRespaldo.Estado.COMPLETADO)
        restaurar_bd.assert_called_once()
        self.assertIn(
            TrabajoRespaldo._meta.db_table,
            restaurar_bd.call_args.kwargs['preservar_tablas'],
        )
        activar_media.assert_called_once()

    def test_solo_se_encola_un_trabajo_y_el_estado_usa_recibo_firmado(self):
        primera = self.client.post(reverse('crear_backup'))
        self.assertEqual(primera.status_code, 202)
        trabajo = primera.json()['job']

        segunda = self.client.post(reverse('crear_backup'))
        self.assertEqual(segunda.status_code, 409)
        self.assertEqual(segunda.json()['job']['id'], trabajo['id'])
        self.assertEqual(TrabajoRespaldo.objects.filter(estado='PENDIENTE').count(), 1)

        respuesta_estado = self.client.get(
            reverse('estado_trabajo_respaldo', args=[trabajo['id']]),
            {'token': trabajo['token']},
        )
        self.assertEqual(respuesta_estado.status_code, 200)
        self.assertEqual(respuesta_estado.json()['job']['estado'], TrabajoRespaldo.Estado.PENDIENTE)

    def test_restauracion_activa_activa_mantenimiento_para_usuarios_operativos(self):
        usuario = UsuarioPersonalizado.objects.create_user(
            username='operativo-mantenimiento', password='PruebaSegura123!', rol='FARMACIA',
        )
        TrabajoRespaldo.objects.create(
            tipo=TrabajoRespaldo.Tipo.RESTAURAR,
            estado=TrabajoRespaldo.Estado.EJECUTANDO,
            iniciado_en=timezone.now(),
        )
        cache.clear()
        self.addCleanup(cache.clear)
        cliente_operativo = Client()
        cliente_operativo.force_login(usuario)

        respuesta = cliente_operativo.get(reverse('farmacia'))

        self.assertEqual(respuesta.status_code, 503)

    def test_restauracion_rechaza_copia_sin_manifiesto_antes_de_ejecutar_sql(self):
        with patch(
            'farmacia.views.backup_views._carga_manifiesto',
            side_effect=backup_views.CopiaNoRestaurable('La copia no tiene un manifiesto verificable.'),
        ), patch('farmacia.views.backup_views._crear_respaldo') as crear_respaldo, \
             patch('farmacia.views.backup_views._restaurar_base_datos') as restaurar_bd:
            respuesta = self.client.post(reverse('restaurar_backup'), {'filename': 'backup_historico.sql.gz'})

        self.assertEqual(respuesta.status_code, 400)
        crear_respaldo.assert_not_called()
        restaurar_bd.assert_not_called()


@skipUnlessDBFeature('has_select_for_update')
class ConcurrenciaInventarioTests(DatosFarmaciaMixin, TransactionTestCase):
    reset_sequences = True

    def setUp(self):
        self.crear_catalogos()
        self.lote = self.crear_lote(existencia=10)

    def test_dos_descuentos_simultaneos_no_generan_stock_negativo(self):
        barrera = threading.Barrier(2)
        resultados = []

        def descontar():
            close_old_connections()
            try:
                barrera.wait(timeout=5)
                with transaction.atomic():
                    descontar_lotes({self.lote.id: 6})
                resultados.append('ok')
            except ValidationError:
                resultados.append('sin_stock')
            finally:
                close_old_connections()

        hilos = [threading.Thread(target=descontar) for _ in range(2)]
        for hilo in hilos:
            hilo.start()
        for hilo in hilos:
            hilo.join(timeout=10)
        self.lote.refresh_from_db()
        self.assertEqual(sorted(resultados), ['ok', 'sin_stock'])
        self.assertEqual(self.lote.existencia, 4)
