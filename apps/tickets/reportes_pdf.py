"""Reportes imprimibles de Dogger con los mismos datos de la exportación Excel."""
from collections import Counter
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from django.http import HttpResponse
from django.utils import timezone
from reportlab.graphics.charts.barcharts import VerticalBarChart
from reportlab.graphics.shapes import Drawing
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image

RED = colors.HexColor('#cf202f')
INK = colors.HexColor('#17243b')
PALE = colors.HexColor('#fff1f2')
GRID = colors.HexColor('#dce5ed')


def generar_pdf_reportes(kpis, tecnicos, usuarios, tickets, filtros, seccion, contenido, comparativo, responsable):
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=landscape(A4), leftMargin=16*mm, rightMargin=16*mm, topMargin=15*mm, bottomMargin=16*mm, title='Dogger · Reporte del sistema')
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(name='DoggerTitulo', parent=styles['Heading1'], fontSize=18, textColor=INK, spaceAfter=4))
    styles.add(ParagraphStyle(name='DoggerSeccion', parent=styles['Heading2'], fontSize=11, textColor=INK, spaceBefore=12, spaceAfter=7))
    styles.add(ParagraphStyle(name='DoggerCelda', parent=styles['BodyText'], fontSize=7, leading=9, textColor=INK, wordWrap='CJK'))
    styles.add(ParagraphStyle(name='DoggerBlanco', parent=styles['DoggerCelda'], textColor=colors.white, fontName='Helvetica-Bold'))
    styles.add(ParagraphStyle(name='DoggerIndicador', parent=styles['BodyText'], alignment=TA_CENTER, fontSize=8, leading=12, textColor=INK))
    titles = {'completo': 'Reporte general del sistema', 'tickets': 'Reporte de tickets', 'tecnicos': 'Desempeño por técnico', 'usuarios': 'Solicitudes por usuario', 'categorias': 'Tickets por categoría', 'ans': 'Cumplimiento ANS', 'comparativo': 'Comparativo de períodos'}
    nombre = titles.get(seccion, titles['completo'])
    p = lambda value, style='DoggerCelda': Paragraph(escape(str(value if value is not None else '')), styles[style])
    logo = Path(__file__).resolve().parents[2] / 'static' / 'images' / 'dogger-logo.png'
    marca = Image(str(logo), width=13*mm, height=13*mm, kind='proportional') if logo.is_file() else p('DOGGER')
    encabezado = Table([[marca, p('DOGGER · MESA DE AYUDA TI', 'DoggerTitulo'), p('Generado: ' + timezone.localtime().strftime('%d/%m/%Y %H:%M') + ' · Responsable: ' + str(responsable))]], colWidths=[18*mm, 155*mm, 85*mm])
    encabezado.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,-1),PALE),('BOX',(0,0),(-1,-1),.6,colors.HexColor('#f1c7cb')),('VALIGN',(0,0),(-1,-1),'MIDDLE'),('PADDING',(0,0),(-1,-1),10)]))
    story = [encabezado, Spacer(1,8*mm), Paragraph(escape(nombre), styles['DoggerTitulo']), p('Filtros: ' + filtros), Spacer(1,4*mm)]
    def tabla(titulo, headers, rows, widths=None):
        story.append(Paragraph(escape(titulo), styles['DoggerSeccion']))
        data = [[p(h, 'DoggerBlanco') for h in headers]] + [[p(v) for v in row] for row in rows]
        if len(data) == 1: data.append([p('Sin registros')] + [p('') for _ in headers[1:]])
        table = Table(data, colWidths=widths, repeatRows=1, hAlign='LEFT')
        table.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),INK),('ROWBACKGROUNDS',(0,1),(-1,-1),[colors.white,colors.HexColor('#f5f7fa')]),('GRID',(0,0),(-1,-1),.3,GRID),('VALIGN',(0,0),(-1,-1),'TOP'),('LEFTPADDING',(0,0),(-1,-1),5),('RIGHTPADDING',(0,0),(-1,-1),5),('TOPPADDING',(0,0),(-1,-1),5),('BOTTOMPADDING',(0,0),(-1,-1),5)]))
        story.append(table)
    if 'resumen' in contenido:
        story.append(Paragraph('Indicadores del período', styles['DoggerSeccion']))
        cards = [Paragraph(escape(str(label)) + '<br/><b>' + escape(str(value)) + '</b>', styles['DoggerIndicador']) for label, value in kpis[:6]]
        cardtable = Table([cards], colWidths=[43*mm]*len(cards))
        cardtable.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,-1),colors.HexColor('#f8fafc')),('BOX',(0,0),(-1,-1),.5,GRID),('INNERGRID',(0,0),(-1,-1),.5,GRID),('TOPPADDING',(0,0),(-1,-1),10),('BOTTOMPADDING',(0,0),(-1,-1),10)]))
        story.append(cardtable)
    def grafico(titulo, pares):
        pares = list(pares)[:8]
        if not pares:
            return
        story.append(Paragraph(escape(titulo), styles['DoggerSeccion']))
        drawing = Drawing(650,150)
        chart = VerticalBarChart(); chart.x = 35; chart.y = 30; chart.width = 560; chart.height = 100
        chart.data = [[valor for _, valor in pares]]; chart.categoryAxis.categoryNames = [str(nombre)[:18] for nombre, _ in pares]; chart.bars[0].fillColor = RED
        chart.valueAxis.valueMin = 0; chart.categoryAxis.labels.fontSize = 8; chart.valueAxis.labels.fontSize = 7
        drawing.add(chart); story.append(drawing)
    if 'graficos' in contenido and tickets:
        if seccion in {'completo', 'tickets'}:
            grafico('Distribución de tickets por estado', Counter(t.get_estado_display() for t in tickets).most_common())
            grafico('Distribución por prioridad', Counter(t.get_prioridad_display() for t in tickets).most_common())
        if seccion in {'completo', 'categorias'}:
            grafico('Tickets por categoría', Counter(t.categoria.nombre if t.categoria else 'Sin categoría' for t in tickets).most_common())
        if seccion in {'completo', 'tecnicos'}:
            grafico('Tickets asignados por técnico', [(fila[0], fila[1]) for fila in tecnicos])
        if seccion in {'completo', 'usuarios'}:
            grafico('Solicitudes por usuario', [(fila[0], fila[2]) for fila in usuarios])
        if seccion in {'completo', 'ans'}:
            grafico('Cumplimiento ANS', [(nombre, valor) for nombre, valor in kpis if nombre in {'Vencidos (ANS)', 'SLA cumplidos', 'SLA incumplidos'}])
        if seccion == 'comparativo' and comparativo:
            grafico('Comparativo · período seleccionado', [(fila[0], fila[2]) for fila in comparativo])
        if seccion in {'completo', 'tickets'}:
            meses = Counter(timezone.localtime(t.fecha_creacion).strftime('%Y-%m') for t in tickets if t.fecha_creacion)
            grafico('Tendencia de solicitudes por mes', sorted(meses.items())[-8:])
    if 'tecnicos' in contenido: tabla('Desempeño por técnico', ['Técnico','Asignados','Resueltos','En curso','Promedio (h)','Resolución'], tecnicos)
    if 'usuarios' in contenido: tabla('Solicitudes por usuario', ['Solicitante','Correo','Creados','Abiertos','Resueltos','Cerrados','Estado','Promedio (h)'], usuarios)
    if 'categorias' in contenido: tabla('Tickets por categoría', ['Categoría','Tickets'], Counter(t.categoria.nombre if t.categoria else 'Sin categoría' for t in tickets).most_common())
    if 'ans' in contenido: tabla('Cumplimiento ANS', ['Indicador','Tickets'], [(a,b) for a,b in kpis if a in {'Vencidos (ANS)','SLA cumplidos','SLA incumplidos'}])
    if 'comparativo' in contenido and comparativo is not None: tabla('Comparativo con el período anterior equivalente', ['Indicador','Período anterior','Período seleccionado'], comparativo)
    if 'detalle' in contenido:
        filas = [(t.codigo, t.titulo, t.categoria.nombre if t.categoria else 'Sin categoría', t.get_prioridad_display(), t.get_estado_display(), t.tecnico_asignado.nombre if t.tecnico_asignado else 'Sin asignar', timezone.localtime(t.fecha_creacion).strftime('%d/%m/%Y')) for t in tickets]
        tabla('Detalle de tickets', ['Código','Título','Categoría','Prioridad','Estado','Técnico','Creación'], filas, [29*mm,61*mm,43*mm,24*mm,26*mm,44*mm,31*mm])
    def pie(canvas, document):
        canvas.setFont('Helvetica', 7); canvas.setFillColor(colors.HexColor('#64748b'))
        canvas.drawString(16*mm, 9*mm, 'Dogger HelpDesk · ' + nombre)
        canvas.drawRightString(landscape(A4)[0]-16*mm, 9*mm, 'Página ' + str(document.page))
    doc.build(story, onFirstPage=pie, onLaterPages=pie)
    response = HttpResponse(buffer.getvalue(), content_type='application/pdf')
    response['Content-Disposition'] = 'attachment; filename="dogger_reporte.pdf"'
    return response


def generar_pdf_auditoria(filas, responsable):
    """Registros de monitoreo autorizados por la vista de administración."""
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=landscape(A4), leftMargin=12*mm, rightMargin=12*mm, topMargin=12*mm, bottomMargin=14*mm, title='Dogger · Auditoría de monitoreo')
    styles = getSampleStyleSheet()
    small = ParagraphStyle('AuditoriaCelda', parent=styles['BodyText'], fontSize=6.5, leading=8, wordWrap='CJK')
    header = ParagraphStyle('AuditoriaCabecera', parent=small, textColor=colors.white, fontName='Helvetica-Bold')
    p = lambda value, style=small: Paragraph(escape(str(value or '')), style)
    story = [Paragraph('Dogger · Auditoría de monitoreo', styles['Title']), p('Generado: ' + timezone.localtime().strftime('%d/%m/%Y %H:%M') + ' · Responsable: ' + str(responsable)), p('Últimos 2.000 registros disponibles.'), Spacer(1,8*mm)]
    headers = ['ID', 'Fecha', 'Acción', 'Zona', 'Supervisor / cuenta', 'Responsable', 'Detalle y comentarios', 'Motivo / resultado', 'IP / versión']
    data = [[p(h, header) for h in headers]]
    for a in filas:
        fecha = timezone.localtime(a.fecha).strftime('%d/%m/%Y %H:%M') if a.fecha else ''
        values = [a.pk, fecha, a.get_accion_display(), a.zona_nombre, ' / '.join(filter(None, [getattr(a.observador, 'nombre', ''), a.cuenta])), getattr(a.actor, 'nombre', ''), ' — '.join(filter(None, [a.detalle, a.comentarios])), ' / '.join(filter(None, [a.motivo, a.resultado])), ' / '.join(filter(None, [a.ip_origen, a.version_sistema]))]
        data.append([p(v) for v in values])
    if len(data) == 1: data.append([p('Sin registros')] + [p('') for _ in headers[1:]])
    table = Table(data, colWidths=[13*mm,25*mm,27*mm,24*mm,36*mm,25*mm,57*mm,39*mm,27*mm], repeatRows=1)
    table.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),INK),('ROWBACKGROUNDS',(0,1),(-1,-1),[colors.white,colors.HexColor('#f5f7fa')]),('GRID',(0,0),(-1,-1),.3,GRID),('VALIGN',(0,0),(-1,-1),'TOP')]))
    story.append(table)
    def pie(canvas, document):
        canvas.setFont('Helvetica', 7); canvas.setFillColor(colors.HexColor('#64748b'))
        canvas.drawString(12*mm, 7*mm, 'Dogger HelpDesk · Auditoría de monitoreo')
        canvas.drawRightString(landscape(A4)[0]-12*mm, 7*mm, 'Página ' + str(document.page))
    doc.build(story, onFirstPage=pie, onLaterPages=pie)
    response = HttpResponse(buffer.getvalue(), content_type='application/pdf')
    response['Content-Disposition'] = 'attachment; filename="dogger_auditoria.pdf"'
    return response
