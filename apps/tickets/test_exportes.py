"""Exportaciones a Excel: estilo corporativo y gráficas de trazabilidad."""

from io import BytesIO
from types import SimpleNamespace

from django.test import TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from apps.accounts.models import Usuario
from apps.tickets.models import SecuenciaConsecutivo, Ticket
from apps.tickets.test_helpers import crear_ticket_prueba


@override_settings(STORAGES={
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
})
class ExportesCorporativosTest(TransactionTestCase):
    def setUp(self):
        SecuenciaConsecutivo.objects.get_or_create(pk=1, defaults={"ultimo": 0})
        self.admin = Usuario.objects.create_user(
            email="adm@x.com", password="x", nombre="Adm", rol=Usuario.Rol.ADMIN
        )
        self.tec = Usuario.objects.create_user(
            email="tec@x.com", password="x", nombre="Tec", rol=Usuario.Rol.TECNICO
        )
        crear_ticket_prueba(
            titulo="Impresora", descripcion="d", solicitante_nombre="Ana",
            solicitante_email="ana@x.com", tecnico_asignado=self.tec,
        )
        crear_ticket_prueba(
            titulo="Red", descripcion="d", solicitante_nombre="Luis",
            solicitante_email="luis@x.com", estado=Ticket.Estado.RESUELTO,
        )
        self.client.force_login(self.admin)

    def test_reporte_con_graficas_y_estilo(self):
        respuesta = self.client.get(reverse("tickets:exportar_reportes"))
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn("spreadsheetml.sheet", respuesta["Content-Type"])
        wb = load_workbook(BytesIO(respuesta.content))
        self.assertEqual(
            set(wb.sheetnames),
            {"Resumen", "Por técnico", "Por usuario", "Gráficas", "Tickets filtrados"},
        )
        # Encabezado corporativo: banda negra con texto blanco.
        resumen = wb["Resumen"]
        self.assertEqual(resumen["A1"].fill.start_color.rgb, "00171412")
        self.assertEqual(resumen["A1"].font.color.rgb, "00FFFFFF")
        # Hay gráficas nativas editables para la trazabilidad.
        con_graficas = [ws for ws in wb.worksheets if getattr(ws, "_charts", [])]
        self.assertTrue(con_graficas, "El reporte debe incluir gráficas")
        nombres = {type(ch).__name__ for ws in con_graficas for ch in ws._charts}
        self.assertIn("BarChart", nombres)
        self.assertIn("PieChart", nombres)

    def test_tickets_con_resumen_por_estado(self):
        respuesta = self.client.get(reverse("tickets:exportar_admin"))
        self.assertEqual(respuesta.status_code, 200)
        wb = load_workbook(BytesIO(respuesta.content))
        ws = wb["Tickets"]
        textos = [ws.cell(row=r, column=14).value for r in range(4, 10)]
        self.assertIn("Resumen por estado", textos)
        self.assertTrue(getattr(ws, "_charts", []))

    def test_reporte_personalizado_respeta_modulo_y_contenido(self):
        respuesta = self.client.get(reverse("tickets:exportar_reportes"), {
            "configurar": "1", "seccion": "tecnicos",
            "contenido": ["tecnicos", "detalle", "usuarios"],
        })
        self.assertEqual(respuesta.status_code, 200)
        wb = load_workbook(BytesIO(respuesta.content))
        self.assertEqual(set(wb.sheetnames), {"Por técnico", "Tickets filtrados"})
        self.assertTrue(all(not ws._charts for ws in wb.worksheets))

    def test_reporte_personalizado_exige_contenido_valido(self):
        respuesta = self.client.get(reverse("tickets:exportar_reportes"), {
            "configurar": "1", "seccion": "tickets", "contenido": "tecnicos",
        })
        self.assertEqual(respuesta.status_code, 400)

    def test_reportes_categorias_y_ans_con_datos_reales(self):
        for modulo, contenido, hoja in (("categorias", "categorias", "Por categoría"), ("ans", "ans", "Cumplimiento ANS")):
            with self.subTest(modulo=modulo):
                respuesta = self.client.get(reverse("tickets:exportar_reportes"), {
                    "configurar": "1", "seccion": modulo, "contenido": contenido,
                    "estado": Ticket.Estado.ABIERTO,
                })
                self.assertEqual(respuesta.status_code, 200)
                wb = load_workbook(BytesIO(respuesta.content))
                self.assertEqual(wb.sheetnames, [hoja])
                self.assertGreater(wb[hoja].max_row, 3)

    def test_exportacion_avanzada_no_admite_tecnico(self):
        self.client.force_login(self.tec)
        respuesta = self.client.get(reverse("tickets:exportar_reportes"), {"configurar": "1", "contenido": "detalle"})
        self.assertEqual(respuesta.status_code, 403)

    def test_comparativo_requiere_periodo_y_crea_hoja(self):
        url = reverse("tickets:exportar_reportes")
        params = {"configurar": "1", "seccion": "comparativo", "contenido": "comparativo"}
        self.assertEqual(self.client.get(url, params).status_code, 400)
        params.update({"desde": "2026-01-01", "hasta": "2026-01-31"})
        respuesta = self.client.get(url, params)
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(load_workbook(BytesIO(respuesta.content)).sheetnames, ["Comparativo"])

    def test_reporte_pdf_respeta_la_seleccion(self):
        respuesta = self.client.get(reverse("tickets:exportar_reportes"), {
            "configurar": "1", "seccion": "tickets", "formato": "pdf",
            "contenido": ["resumen", "graficos", "detalle"],
        })
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta["Content-Type"], "application/pdf")
        self.assertTrue(respuesta.content.startswith(b"%PDF-"))

    def test_pdf_de_todos_los_modulos(self):
        for seccion, contenido in (("completo", "resumen"), ("tecnicos", "tecnicos"), ("usuarios", "usuarios"), ("categorias", "categorias"), ("ans", "ans")):
            with self.subTest(seccion=seccion):
                respuesta = self.client.get(reverse("tickets:exportar_reportes"), {
                    "configurar": "1", "seccion": seccion, "formato": "pdf",
                    "contenido": [contenido, "graficos"],
                })
                self.assertEqual(respuesta.status_code, 200)
                self.assertTrue(respuesta.content.startswith(b"%PDF-"))

    def test_pdf_auditoria_respeta_permiso_de_administrador(self):
        url = reverse("tickets:monitoreo_auditoria_exportar")
        respuesta = self.client.get(url, {"formato": "pdf"})
        self.assertEqual(respuesta.status_code, 200)
        self.assertTrue(respuesta.content.startswith(b"%PDF-"))
        self.client.force_login(self.tec)
        self.assertEqual(self.client.get(url, {"formato": "pdf"}).status_code, 403)

    def test_datos_no_se_interpretan_como_formulas(self):
        crear_ticket_prueba(
            titulo="=1+1", descripcion="d", solicitante_nombre="Ana",
            solicitante_email="ana@x.com",
        )
        respuesta = self.client.get(reverse("tickets:exportar_admin"))
        ws = load_workbook(BytesIO(respuesta.content))["Tickets"]
        celda = next(c for row in ws.iter_rows(min_col=2, max_col=2) for c in row if c.value == "'=1+1")
        self.assertEqual(celda.data_type, "s")
        self.assertFalse(ws.sheet_view.showGridLines)
        self.assertEqual(ws.page_setup.fitToWidth, 1)

    def test_auditoria_y_zona_filtran_todas_las_filas(self):
        from apps.tickets.views_monitoreo import _xlsx_auditoria
        from apps.tickets.views_observador import _xlsx_zona

        auditoria = SimpleNamespace(
            pk=1, fecha=timezone.now(), get_accion_display=lambda: "Cambio",
            zona_nombre="Zona", observador=None, cuenta="=1+1", actor=None,
            detalle="", comentarios="", motivo="", resultado="", ip_origen="",
            version_sistema="",
        )
        response = _xlsx_auditoria([auditoria, auditoria])
        ws = load_workbook(BytesIO(response.content))["Auditoría"]
        self.assertEqual(ws.auto_filter.ref, "A2:L4")
        self.assertEqual(ws["F3"].value, "'=1+1")
        self.assertEqual(ws.print_title_rows, "$1:$2")

        filas = [{"nombre": "=1+1", "email": "a@x.com", "total": 0,
                  "abiertos": 0, "cerrados_total": 0, "avance": 0, "estado": "verde"}]
        response = _xlsx_zona(SimpleNamespace(nombre="Zona"), filas, [])
        wb = load_workbook(BytesIO(response.content))
        self.assertEqual(wb["Zona"].auto_filter.ref, "A2:G3")
        self.assertEqual(wb["Zona"]["A3"].value, "'=1+1")
        self.assertEqual(wb["Tickets"].auto_filter.ref, "A2:F2")
