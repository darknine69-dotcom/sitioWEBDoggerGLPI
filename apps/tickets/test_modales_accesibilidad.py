"""Accesibilidad de las ventanas modales.

Las ventanas se abren desde muchos sitios distintos (botones con
`data-open-modal`, scripts que agregan la clase `open`, respuestas AJAX), así
que el foco y el teclado no pueden depender de cada plantilla: los maneja un
solo bloque de `dogger.js`.

Estas pruebas fijan dos cosas:

* el marcado de todas las `.modal-overlay` tiene rol, modalidad y un nombre
  accesible (un `aria-label` o un `aria-labelledby` que exista de verdad);
* el JavaScript central conserva la trampa de foco, la restauración del foco,
  el Escape solo para la ventana superior y el opt-out de los modales que
  validan cambios antes de cerrar (Programador).
"""
import re
from pathlib import Path

from django.test import SimpleTestCase

RAIZ = Path(__file__).resolve().parents[2]
PLANTILLAS = RAIZ / "templates"
DOGGER_JS = RAIZ / "static" / "js" / "dogger.js"
PROGRAMADOR_JS = RAIZ / "static" / "js" / "programador.js"
PROGRAMADOR_HTML = PLANTILLAS / "programador" / "programador.html"

MODAL = re.compile(
    r'<div\b[^>]*\bclass="[^"]*\bmodal-overlay\b[^"]*"[^>]*>', re.S
)
CIERRE = re.compile(
    r'<button\b[^>]*class="[^"]*\bmodal-close\b[^"]*"[^>]*>(.*?)</button>',
    re.S,
)


def atributo(etiqueta, nombre):
    """Valor de un atributo HTML, o None si no está."""
    encontrado = re.search(r'\b%s="([^"]*)"' % nombre, etiqueta)
    return encontrado.group(1) if encontrado else None


class MarcadoDeModales(SimpleTestCase):
    def _plantillas(self):
        for ruta in sorted(PLANTILLAS.rglob("*.html")):
            yield ruta, ruta.read_text(encoding="utf-8")

    def test_todas_las_ventanas_tienen_rol_y_nombre(self):
        revisadas = 0
        for ruta, texto in self._plantillas():
            ids = set(re.findall(r'\bid="([^"]+)"', texto))
            for modal in MODAL.finditer(texto):
                revisadas += 1
                etiqueta = modal.group(0)
                with self.subTest(plantilla=ruta.name, modal=atributo(etiqueta, "id")):
                    self.assertEqual(atributo(etiqueta, "role"), "dialog")
                    self.assertEqual(atributo(etiqueta, "aria-modal"), "true")

                    etiquetado = atributo(etiqueta, "aria-labelledby")
                    rotulo = atributo(etiqueta, "aria-label")
                    self.assertTrue(
                        etiquetado or rotulo,
                        "La ventana necesita aria-labelledby o aria-label.",
                    )
                    if etiquetado:
                        self.assertIn(
                            etiquetado,
                            ids,
                            "aria-labelledby apunta a un id que no existe.",
                        )
        self.assertGreaterEqual(revisadas, 10, "No se encontraron las ventanas esperadas.")

    def test_los_botones_de_cerrar_con_simbolo_tienen_rotulo(self):
        for ruta, texto in self._plantillas():
            for cierre in CIERRE.finditer(texto):
                etiqueta, contenido = cierre.group(0), cierre.group(1)
                visible = re.sub(r"<[^>]+>", "", contenido).strip()
                if not atributo(etiqueta, "aria-label") and visible in {
                    "&times;", "×", "X", "x",
                }:
                    self.fail(f"{ruta.name}: botón de cerrar sin aria-label.")

    def test_las_ventanas_del_programador_cierran_manual(self):
        """El Programador valida cambios sin guardar antes de cerrar."""
        for modal in re.finditer(
            r'<div\b[^>]*\bclass="[^"]*\bmodal-overlay\b[^"]*\bprog-modal\b[^"]*"[^>]*>',
            PROGRAMADOR_HTML.read_text(encoding="utf-8"),
            re.S,
        ):
            with self.subTest(modal=atributo(modal.group(0), "id")):
                self.assertIn(
                    "data-modal-manual",
                    modal.group(0),
                    "El cierre del Programador no debe saltarse su validación.",
                )

    def test_la_confirmacion_compartida_tambien_es_un_dialogo(self):
        base = (PLANTILLAS / "base.html").read_text(encoding="utf-8")
        confirmacion = re.search(
            r'<div\b[^>]*\bid="confirm-overlay"[^>]*>', base, re.S
        )
        self.assertIsNotNone(confirmacion)
        etiqueta = confirmacion.group(0)
        self.assertEqual(atributo(etiqueta, "role"), "dialog")
        self.assertEqual(atributo(etiqueta, "aria-modal"), "true")
        self.assertIn("data-modal-manual", etiqueta)
        self.assertIn(atributo(etiqueta, "aria-labelledby"), base)


class ComportamientoCentralDeModales(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.js = DOGGER_JS.read_text(encoding="utf-8")
        cls.programador = PROGRAMADOR_JS.read_text(encoding="utf-8")

    def test_foco_entra_y_vuelve_al_abrir_y_cerrar(self):
        for aguja in (
            "modalOrigen",
            "pilaModales",
            "focoInicial",
            "enfocar(origen)",
            "document.body.style.overflow",
        ):
            self.assertIn(aguja, self.js)

    def test_trampa_de_tab_para_cualquier_modal(self):
        self.assertIn("controlesModal(modal)", self.js)
        self.assertIn('e.key === "Tab"', self.js)
        self.assertIn("e.shiftKey", self.js)
        self.assertIn("[aria-hidden=\"true\"]", self.js)

    def test_escape_cierra_solo_la_ventana_superior(self):
        self.assertIn("pilaModales[pilaModales.length - 1]", self.js)
        self.assertNotIn(
            'querySelectorAll(".modal-overlay.open").forEach(closeModal)',
            self.js,
        )

    def test_los_scripts_que_abren_con_clase_quedan_cubiertos(self):
        self.assertIn("new MutationObserver", self.js)
        self.assertIn('attributeFilter: ["class"]', self.js)
        self.assertIn("window.DoggerModal", self.js)

    def test_las_ventanas_de_cierre_propio_no_se_cierran_por_fuera(self):
        self.assertIn("data-modal-manual", self.js)
        self.assertIn("function pedirCierre", self.js)

    def test_la_confirmacion_compartida_entra_en_la_pila_de_foco(self):
        self.assertIn("abrirModalEl(confirmOverlay)", self.js)
        self.assertIn("cerrarModalEl(confirmOverlay)", self.js)
        self.assertIn("defaultPrevented", self.js)

    def test_programador_no_duplica_la_trampa_de_tab(self):
        self.assertNotIn("#modalEvento.open, #modalDisp.open", self.programador)
        self.assertNotIn('event.key !== "Tab"', self.programador)
