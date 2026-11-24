"""Prepara borradores visuales sin sustituir los manuales publicados."""
from pathlib import Path
from docx import Document
from docx.shared import Cm
from docx.enum.text import WD_ALIGN_PARAGRAPH

ROOT = Path(__file__).resolve().parent.parent
IMAGENES = ROOT / "docs" / "capturas_manual_actual"
DESTINO = ROOT / "docs" / "manual_borradores"
ORIGINALES = ROOT / "apps" / "accounts" / "documentos"

VISTAS = {
    "admin": ("Administrador", "manual-administrador.docx", [("panel", "Panel principal"), ("tickets", "Tickets"), ("crear", "Nueva solicitud"), ("detalle", "Detalle de ticket"), ("accesos", "Accesos"), ("modal-nueva-cuenta", "Formulario de cuenta"), ("categorias", "Categorías"), ("monitoreo", "Monitoreo"), ("reportes", "Reportes"), ("papelera", "Papelera"), ("calendario", "Calendario"), ("notificaciones", "Notificaciones"), ("ayuda", "Ajustes y ayuda")]),
    "tecnico": ("Técnico", "manual-tecnico.docx", [("panel", "Panel del técnico"), ("tickets", "Tickets"), ("detalle", "Detalle de ticket"), ("monitoreo", "Monitoreo"), ("historial", "Historial"), ("calendario", "Calendario"), ("notificaciones", "Notificaciones"), ("ayuda", "Ajustes y ayuda")]),
    "observador": ("Observador", "manual-tecnico.docx", [("monitoreo", "Monitoreo"), ("usuarios", "Usuarios"), ("lista", "Mi lista"), ("zonas", "Zonas"), ("zona", "Detalle de zona"), ("notificaciones", "Notificaciones"), ("ayuda", "Ajustes y ayuda")]),
    "usuario": ("Punto de venta", "manual-usuario.docx", [("panel", "Mi panel"), ("crear", "Reportar incidencia"), ("detalle", "Detalle de solicitud"), ("categorias", "Categorías"), ("papelera", "Papelera"), ("notificaciones", "Notificaciones"), ("ayuda", "Ajustes y ayuda")]),
}

DESTINO.mkdir(parents=True, exist_ok=True)
for rol, (nombre, plantilla, pantallas) in VISTAS.items():
    doc = Document(ORIGINALES / plantilla)
    cuerpo = doc._element.body
    for elemento in list(cuerpo):
        if not elemento.tag.endswith("}sectPr"):
            cuerpo.remove(elemento)
    doc.add_paragraph().add_run(f"Manual de {nombre}").bold = True
    doc.add_paragraph("BORRADOR VISUAL — capturas de demostración; no sustituye el manual publicado.")
    doc.add_paragraph("Las pantallas mostradas contienen exclusivamente datos ficticios.")
    for numero, (clave, titulo) in enumerate(pantallas, 1):
        ruta = IMAGENES / f"{rol}-{clave}.png"
        if not ruta.exists():
            continue
        doc.add_paragraph().add_run(f"{numero}. {titulo}").bold = True
        parrafo = doc.add_paragraph()
        parrafo.alignment = WD_ALIGN_PARAGRAPH.CENTER
        parrafo.add_run().add_picture(str(ruta), width=Cm(16))
        doc.add_paragraph(f"Figura {numero}. {titulo} en el entorno de demostración.")
    doc.save(DESTINO / f"borrador-{rol}.docx")
