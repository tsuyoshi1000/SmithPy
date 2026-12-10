"""Exportacao de imagem da Carta de Smith.

A imagem exportada junta tres partes, lado a lado:

    [painel de controles] [carta de Smith] [legenda de cores]

- painel: as entradas e os resultados do lado esquerdo da janela (sem a
  barra de botoes do topo), desenhados pelo proprio Qt (`QWidget.render`);
- carta: a area visivel da carta, recortada nas margens brancas em volta;
- legenda: o que cada cor desenhada na carta representa. Ela existe so na
  imagem exportada e e montada a partir de `SmithChartView.legend_entries`
  (elementos plotados) e `SmithChartView.STATIC_LEGEND` (escalas fixas).

Raster (PNG/JPEG/TIFF/BMP) e PDF: tudo e desenhado num QImage em alta
resolucao e entregue ao matplotlib (`Figure.savefig`) para gravar com o dpi
certo. A carta passa pelo `ImageExporter` do PyQtGraph, que engrossa as linhas
na mesma proporcao da resolucao (desenhar a cena direto deixaria linhas de
1 px). SVG: o mesmo layout desenhado num QSvgGenerator, vetorial.
"""

import os

import numpy as np
import pyqtgraph.exporters as pg_exporters
from PySide6.QtCore import Qt, QPoint, QPointF, QRect, QRectF, QSize
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QImage, QPainter, QPen, QRegion
from PySide6.QtSvg import QSvgGenerator
from PySide6.QtWidgets import QFileDialog

TARGET_DPI = 450
TARGET_WIDTH_PX = 4500          # largura total da imagem raster
_RASTER_EXTS = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp"}

# layout, em unidades logicas (= pixels de tela)
MARGIN = 16
GAP = 16
LEGEND_WIDTH = 340
MIN_CHART_HEIGHT = 900
BG_COLOR = QColor("#f0f4f8")    # mesmo fundo da janela do programa
BOX_BORDER = QColor("#c7d3df")
TEXT_COLOR = QColor("#18202a")
HEADER_COLOR = QColor("#3a4f66")


# ----------------------------------------------------------------------
# carta
# ----------------------------------------------------------------------

def _qimage_to_rgba(qimg):
    img = qimg.convertToFormat(QImage.Format_RGBA8888)
    w, h = img.width(), img.height()
    arr = np.frombuffer(img.constBits(), dtype=np.uint8).reshape(h, img.bytesPerLine())
    return arr[:, :w * 4].reshape(h, w, 4).copy()


def _export_chart(plot_item, scale):
    """QImage da area da carta com `scale` pixels por pixel de tela."""
    exporter = pg_exporters.ImageExporter(plot_item)
    w = exporter.parameters()['width']
    h = exporter.parameters()['height']
    exporter.parameters()['width'] = max(1, int(round(w * scale)))
    exporter.parameters()['height'] = max(1, int(round(h * scale)))
    return exporter.export(toBytes=True)


def _chart_content_rect(plot_item):
    """Retangulo (pixels de tela, relativo a area da carta) que contem o
    desenho, sem as margens brancas que sobram quando a janela e larga."""
    rgba = _qimage_to_rgba(_export_chart(plot_item, 1.0))
    h, w = rgba.shape[:2]
    ys, xs = np.nonzero((rgba[..., :3] < 245).any(axis=2))
    if ys.size == 0:
        return QRectF(0, 0, w, h)
    pad = 10
    x0, y0 = max(xs.min() - pad, 0), max(ys.min() - pad, 0)
    x1, y1 = min(xs.max() + 1 + pad, w), min(ys.max() + 1 + pad, h)
    return QRectF(x0, y0, x1 - x0, y1 - y0)


# ----------------------------------------------------------------------
# legenda
# ----------------------------------------------------------------------

def _font(px, bold=False):
    f = QFont()
    f.setFamilies(["Bahnschrift", "Segoe UI"])
    f.setPixelSize(px)   # em pixels: nao depende do dpi do dispositivo de saida
    f.setBold(bold)
    return f


SWATCH_W, SWATCH_H = 46, 18


def _draw_swatch(painter, rect, kind, color, sample):
    """Amostra do elemento: ponto, 'x', linha, tracejado, hachura ou texto."""
    c = QColor(color)
    cx, cy = rect.center().x(), rect.center().y()
    painter.save()
    painter.setRenderHint(QPainter.Antialiasing)
    if kind == 'point':
        painter.setPen(QPen(c, 1))
        painter.setBrush(c)
        painter.drawEllipse(QPointF(cx, cy), 5, 5)
    elif kind == 'x':
        painter.setPen(QPen(c, 2.2))
        painter.drawLine(QPointF(cx - 5, cy - 5), QPointF(cx + 5, cy + 5))
        painter.drawLine(QPointF(cx - 5, cy + 5), QPointF(cx + 5, cy - 5))
    elif kind in ('line', 'dashed'):
        pen = QPen(c, 2.4 if kind == 'line' else 2.0)
        pen.setCapStyle(Qt.FlatCap)
        if kind == 'dashed':
            pen.setStyle(Qt.DashLine)
        painter.setPen(pen)
        painter.drawLine(QPointF(rect.left() + 2, cy), QPointF(rect.right() - 2, cy))
    elif kind == 'hatch':
        fill = QColor(c)
        fill.setAlpha(200)
        painter.setPen(QPen(c, 1.5))
        painter.setBrush(fill)
        painter.setOpacity(0.35)
        painter.drawRect(rect.adjusted(4, 1, -4, -1))
        painter.setOpacity(1.0)
        painter.setBrush(Qt.NoBrush)
        hatch_pen = QPen(c, 1.0)
        painter.setPen(hatch_pen)
        r = rect.adjusted(4, 1, -4, -1)
        painter.setClipRect(r)
        step = 5.0
        x = r.left() - r.height()
        while x < r.right():
            painter.drawLine(QPointF(x, r.bottom()), QPointF(x + r.height(), r.top()))
            painter.drawLine(QPointF(x, r.top()), QPointF(x + r.height(), r.bottom()))
            x += step
        painter.setClipping(False)
        painter.setPen(QPen(c, 1.5))
        painter.drawRect(r)
    elif kind == 'text':
        font = _font(12, bold=True)
        painter.setFont(font)
        if color == 'black':
            # rotulos de r e x: texto preto com fundo amarelo, como na carta
            w = QFontMetricsF(font).horizontalAdvance(sample) + 6
            painter.fillRect(QRectF(cx - w / 2, rect.top() + 1, w, rect.height() - 2), QColor('yellow'))
        painter.setPen(c)
        painter.drawText(rect, Qt.AlignCenter, sample)
    painter.restore()


def _wrap(text, fm, width):
    """Quebra `text` em linhas de no maximo `width` (quebra so entre palavras)."""
    lines, current = [], ""
    for word in text.split():
        candidate = f"{current} {word}" if current else word
        if current and fm.horizontalAdvance(candidate) > width:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)
    return lines


def _draw_legend(painter, x, y, width, sections, device):
    """Desenha a legenda em (x, y) e devolve a altura usada. Com painter=None,
    so mede (usado para dimensionar a imagem antes de desenhar).

    As descricoes sao quebradas em linhas aqui (`_wrap`) e desenhadas linha a
    linha: a quebra automatica do Qt (Qt.TextWordWrap) decidia diferente ao
    medir e ao desenhar no SVG, e uma linha extra invadia o item de baixo."""
    pad = 16
    text_x = pad + SWATCH_W + 10
    text_w = width - text_x - pad
    cy = y + pad

    def metrics(font):
        return QFontMetricsF(font, device)

    title_font = _font(19, bold=True)
    fm = metrics(title_font)
    if painter is not None:
        painter.setFont(title_font)
        painter.setPen(TEXT_COLOR)
        painter.drawText(QPointF(x + pad, cy + fm.ascent()), "Legenda de cores")
    cy += fm.height() + 4

    header_font = _font(14, bold=True)
    entry_font = _font(13)
    fmh = metrics(header_font)
    fme = metrics(entry_font)
    for header, entries in sections:
        if not entries:
            continue
        cy += 10
        if painter is not None:
            painter.setFont(header_font)
            painter.setPen(HEADER_COLOR)
            painter.drawText(QPointF(x + pad, cy + fmh.ascent()), header)
        cy += fmh.height() + 6
        for kind, color, label, sample in entries:
            # margem de 6 px: o texto no SVG sai um pouco mais largo que na tela
            lines = _wrap(label, fme, text_w - 6)
            text_h = fme.lineSpacing() * (len(lines) - 1) + fme.height()
            if painter is not None:
                swatch = QRectF(x + pad, cy + fme.height() / 2 - SWATCH_H / 2, SWATCH_W, SWATCH_H)
                _draw_swatch(painter, swatch, kind, color, sample)
                painter.setFont(entry_font)
                painter.setPen(TEXT_COLOR)
                for i, line in enumerate(lines):
                    painter.drawText(QPointF(x + text_x, cy + fme.ascent() + i * fme.lineSpacing()), line)
            cy += max(text_h, SWATCH_H) + 7
    return cy - y + pad


def _legend_sections(canvas):
    return [("Elementos plotados", canvas.legend_entries()),
            ("Escalas da carta", list(canvas.STATIC_LEGEND))]


# ----------------------------------------------------------------------
# composicao
# ----------------------------------------------------------------------

class _Layout:
    """Posicoes (em unidades logicas) do painel, da carta e da legenda."""

    def __init__(self, panel, crop, legend_h):
        pw = panel[1].width() if panel else 0
        ph = panel[1].height() if panel else 0
        content_h = max(ph, legend_h, MIN_CHART_HEIGHT)
        chart_h = content_h
        chart_w = chart_h * crop.width() / crop.height()

        x = MARGIN
        self.panel_pos = QPoint(x, MARGIN)
        if panel:
            x += pw + GAP
        self.chart = QRectF(x, MARGIN, chart_w, chart_h)
        x += chart_w + GAP
        self.legend = QRectF(x, MARGIN, LEGEND_WIDTH, legend_h)
        self.width = int(np.ceil(x + LEGEND_WIDTH + MARGIN))
        self.height = int(np.ceil(MARGIN + content_h + MARGIN))


def _paint(painter, layout, panel, sections, draw_chart, device):
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setRenderHint(QPainter.TextAntialiasing)
    painter.setRenderHint(QPainter.SmoothPixmapTransform)
    painter.fillRect(QRectF(0, 0, layout.width, layout.height), BG_COLOR)

    # carta, numa caixa branca
    painter.fillRect(layout.chart, Qt.white)
    draw_chart(painter, layout.chart)
    painter.setPen(QPen(BOX_BORDER, 1))
    painter.setBrush(Qt.NoBrush)
    painter.drawRect(layout.chart)

    # legenda, numa caixa branca arredondada (mesmo estilo dos grupos do painel)
    painter.setPen(QPen(BOX_BORDER, 1))
    painter.setBrush(Qt.white)
    painter.drawRoundedRect(layout.legend, 8, 8)
    _draw_legend(painter, layout.legend.x(), layout.legend.y(), LEGEND_WIDTH, sections, device)

    # painel de controles: o Qt desenha os widgets como estao na tela
    if panel:
        widget, rect = panel
        painter.save()
        painter.translate(layout.panel_pos)
        widget.render(painter, QPoint(0, 0), QRegion(rect))
        painter.restore()


def _save_raster_or_pdf(canvas, panel, file_name, ext):
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib.figure import Figure

    plot_item = canvas.getPlotItem()
    crop = _chart_content_rect(plot_item)
    sections = _legend_sections(canvas)
    metrics_device = QImage(1, 1, QImage.Format_ARGB32_Premultiplied)  # mesmas metricas do QImage final
    layout = _Layout(panel, crop, _draw_legend(None, 0, 0, LEGEND_WIDTH, sections, metrics_device))

    scale = TARGET_WIDTH_PX / layout.width
    # carta em alta resolucao, ja na escala final, recortada nas margens brancas
    k = layout.chart.width() * scale / crop.width()
    chart_img = _export_chart(plot_item, k).copy(QRect(
        int(round(crop.x() * k)), int(round(crop.y() * k)),
        int(round(crop.width() * k)), int(round(crop.height() * k))))

    image = QImage(int(round(layout.width * scale)), int(round(layout.height * scale)),
                   QImage.Format_ARGB32_Premultiplied)
    image.fill(Qt.white)
    painter = QPainter(image)
    painter.scale(scale, scale)
    _paint(painter, layout, panel, sections,
           lambda p, target: p.drawImage(target, chart_img), metrics_device)
    painter.end()

    rgba = _qimage_to_rgba(image)
    h, w = rgba.shape[0], rgba.shape[1]
    fig = Figure(figsize=(w / TARGET_DPI, h / TARGET_DPI), dpi=TARGET_DPI)
    ax = fig.add_axes([0.0, 0.0, 1.0, 1.0])
    ax.axis('off')
    ax.imshow(rgba, interpolation='none')

    save_kwargs = {"facecolor": "white"}
    if ext in _RASTER_EXTS:
        save_kwargs["dpi"] = TARGET_DPI
    fig.savefig(file_name, **save_kwargs)


def _save_svg(canvas, panel, file_name):
    plot_item = canvas.getPlotItem()
    crop = _chart_content_rect(plot_item)
    sections = _legend_sections(canvas)
    generator = QSvgGenerator()   # criado antes do layout: a legenda e medida com as metricas dele
    layout = _Layout(panel, crop, _draw_legend(None, 0, 0, LEGEND_WIDTH, sections, generator))

    # recorte da carta em coordenadas da tela do widget (QGraphicsView)
    scene_rect = plot_item.sceneBoundingRect()
    source_scene = QRectF(scene_rect.x() + crop.x(), scene_rect.y() + crop.y(),
                          crop.width(), crop.height())
    source_view = canvas.mapFromScene(source_scene).boundingRect()

    generator.setFileName(file_name)
    generator.setSize(QSize(layout.width, layout.height))
    generator.setViewBox(QRect(0, 0, layout.width, layout.height))
    generator.setTitle("Carta de Smith - SmithPy")
    painter = QPainter(generator)
    _paint(painter, layout, panel, sections,
           lambda p, target: canvas.render(p, target, source_view, Qt.KeepAspectRatio), generator)
    painter.end()


def save_figure(canvas, parent=None, panel=None):
    """Abre um dialogo de 'Salvar como' e exporta a carta de Smith atual,
    com o painel de controles a esquerda e a legenda de cores a direita.

    `canvas` deve ser uma instancia de `smith_canvas.SmithChartView`.
    `panel` e (widget, QRect): o widget do painel de controles e o trecho dele
    a incluir; com None, a imagem fica so com a carta e a legenda.
    """
    file_filter = (
        "PNG (*.png);;JPEG (*.jpg *.jpeg);;TIFF (*.tif *.tiff);;"
        "BMP (*.bmp);;PDF (*.pdf);;SVG (*.svg)"
    )
    default_name = "smith_chart.png"

    file_name, _ = QFileDialog.getSaveFileName(
        parent, "Salvar imagem da Carta de Smith", default_name, file_filter,
    )
    if not file_name:
        return

    ext = os.path.splitext(file_name)[1].lower()
    if ext == ".svg":
        _save_svg(canvas, panel, file_name)
    else:
        _save_raster_or_pdf(canvas, panel, file_name, ext)
