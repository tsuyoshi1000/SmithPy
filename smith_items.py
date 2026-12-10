"""Itens graficos reutilizaveis do PyQtGraph para a Carta de Smith.

Nao contem nenhuma logica de RF (isso fica em smith_math.py); apenas
componentes visuais e de interacao (texto rotacionado com fundo colorido,
grupos de artefatos removiveis por clique, e uma ViewBox customizada que
expoe hooks de press/drag/release/click para as ferramentas do app).
"""

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Qt, QPointF, QRectF
from PySide6.QtGui import QBrush, QColor, QFont


class RotatedTextItem(pg.TextItem):
    """Texto com fundo colorido (estilo highlight) e rotacao tangencial.

    Substitui o `ax.text(..., bbox=dict(facecolor=...), rotation=...)` do
    matplotlib. Usa a API nativa do pg.TextItem (texto puro + `fill` para o
    fundo, sem HTML) — trocar apenas o tamanho da fonte via `setFont` e muito
    mais barato do que reconstruir HTML/rich-text a cada rotulo, o que
    importa porque a carta reescala o tamanho da fonte de ~300+ rotulos a
    cada passo de zoom (ver `SmithChartView._apply_text_rescale`).
    """

    def __init__(self, text, color='black', bg=None, font_size=8,
                 angle=0.0, anchor=(0.5, 0.5), bold=False):
        fill = pg.mkBrush(bg) if bg else None
        super().__init__(text=text, color=color, anchor=anchor, fill=fill)
        # margem apertada (o padrao do QTextDocument e 4px, deixando as
        # caixinhas de fundo maiores do que o visual original em matplotlib)
        self.textItem.document().setDocumentMargin(1.0)
        self._bold = bold
        self._font_size = None
        # tamanho com que o rotulo foi criado: a reescala do zoom mantem a
        # proporcao entre rotulos pequenos (5 pt) e titulos (8 pt)
        self.base_font_size = font_size
        self.set_font_size(font_size)
        if angle:
            self.setAngle(angle)

    def set_text(self, text, color='black', bg=None, font_size=8, bold=False):
        self.setText(text, color=color)
        self.fill = pg.mkBrush(bg) if bg else pg.mkBrush(None)
        self._bold = bold
        self._font_size = None  # forca reaplicar a fonte (cobre mudanca de bold)
        self.set_font_size(font_size)

    def set_font_size(self, font_size):
        """Troca so o tamanho da fonte (usado para reescalar rotulos
        conforme o zoom) — muito mais barato que refazer o texto todo."""
        if self._font_size is not None and abs(font_size - self._font_size) < 0.05:
            return
        self._font_size = font_size
        font = QFont()
        font.setPointSizeF(font_size)
        font.setBold(self._bold)
        self.setFont(font)


def direction_to_arrow_angle_deg(dx, dy):
    """Converte um vetor direcao (dx,dy) no angulo esperado por pg.ArrowItem.

    Convencao empirica do pyqtgraph: angle=0 aponta para (-1,0); angle=90
    aponta para (0,1). Logo angulo = atan2(dy, -dx)."""
    return np.degrees(np.arctan2(dy, -dx))


def make_arrow(pos, angle_deg, color='black', head_len=14, head_width=10):
    """Cria uma seta (pg.ArrowItem) apontando para `angle_deg` (convencao
    pyqtgraph: 0 graus aponta para a esquerda, sentido anti-horario)."""
    arrow = pg.ArrowItem(
        angle=angle_deg,
        headLen=head_len,
        headWidth=head_width,
        tailLen=None,
        pen=pg.mkPen(color),
        brush=pg.mkBrush(color),
    )
    arrow.setPos(QPointF(pos[0], pos[1]))
    return arrow


def make_hatched_circle(center, radius, color='gray', alpha=200):
    """Circulo preenchido com hachura diagonal (regiao proibida do toco
    duplo). Deve ser adicionado via `viewbox.addItem(item)` para acompanhar
    pan/zoom (nao via `scene().addItem`)."""
    item = pg.QtWidgets.QGraphicsEllipseItem(
        QRectF(center[0] - radius, center[1] - radius, 2 * radius, 2 * radius)
    )
    qcolor = QColor(color)
    qcolor.setAlpha(alpha)
    item.setBrush(QBrush(qcolor, Qt.DiagCrossPattern))
    item.setPen(pg.mkPen(color, width=1.5))
    item.setZValue(-5)
    return item


class DeletableGroup:
    """Um conjunto de itens graficos que podem ser removidos juntos ao clicar
    em qualquer um deles no modo 'apagar'.

    `legend` guarda, para a legenda de cores da imagem exportada, o que cada
    elemento do grupo representa: tuplas (tipo, cor, descricao, amostra), com
    tipo em 'point', 'x', 'line', 'dashed', 'hatch' ou 'text'. Como a legenda
    vive no grupo, ela some junto quando o desenho e apagado ou substituido."""

    __slots__ = ("group_id", "members", "legend")

    def __init__(self, group_id):
        self.group_id = group_id
        self.members = []
        self.legend = []

    def add(self, item):
        self.members.append(item)
        return item


def curve_hit_test(curve_item, view_pos_px, viewbox, tol_px=12.0):
    """Testa se um clique (em pixels de tela, ja convertido para a cena) esta
    proximo o suficiente de uma pg.PlotCurveItem/PlotDataItem, em espaco de
    pixel (equivalente ao `ax.transData.transform` usado no matplotlib).

    `view_pos_px` deve ser a posicao do clique em coordenadas de CENA
    (event.scenePos()). Retorna True/False.
    """
    try:
        xdata, ydata = curve_item.getData()
    except Exception:
        return False
    if xdata is None or ydata is None or len(xdata) < 1:
        return False

    xdata = np.asarray(xdata, dtype=float)
    ydata = np.asarray(ydata, dtype=float)
    finite = np.isfinite(xdata) & np.isfinite(ydata)
    xdata, ydata = xdata[finite], ydata[finite]
    if xdata.size == 0:
        return False

    # converte pontos de dados para coordenadas de cena (pixels)
    pts_scene = np.array([
        [p.x(), p.y()] for p in (
            viewbox.mapViewToScene(QPointF(x, y)) for x, y in zip(xdata, ydata)
        )
    ])

    click = np.array([view_pos_px.x(), view_pos_px.y()], dtype=float)

    if pts_scene.shape[0] < 2:
        d2 = np.sum((pts_scene - click) ** 2, axis=1)
        return bool(np.min(d2) <= tol_px ** 2)

    p0 = pts_scene[:-1]
    p1 = pts_scene[1:]
    seg = p1 - p0
    w = click - p0
    seg_len2 = np.sum(seg * seg, axis=1)
    valid = seg_len2 > 1e-9
    if not np.any(valid):
        d2 = np.sum((pts_scene - click) ** 2, axis=1)
        return bool(np.min(d2) <= tol_px ** 2)

    p0v, segv, wv, seg_len2v = p0[valid], seg[valid], w[valid], seg_len2[valid]
    t = np.clip(np.sum(wv * segv, axis=1) / seg_len2v, 0.0, 1.0)
    proj = p0v + segv * t[:, None]
    d2 = np.sum((proj - click) ** 2, axis=1)
    return bool(np.min(d2) <= tol_px ** 2)


class SmithViewBox(pg.ViewBox):
    """ViewBox customizada com hooks de press/drag/release/click, usados
    pelas ferramentas de arraste (angulo) e clique (apagar) da carta.

    Quando nenhuma ferramenta exclusiva esta ativa, o comportamento padrao
    de pan/zoom do PyQtGraph continua funcionando normalmente.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.on_left_click = None   # callback(view_pos: QPointF, scene_pos: QPointF)
        self.on_drag_start = None   # callback(view_pos: QPointF) -> bool (True = capturado)
        self.on_drag_move = None    # callback(view_pos: QPointF)
        self.on_drag_end = None     # callback(view_pos: QPointF)
        self.on_wheel_zoom = None   # callback(scale_factor: float, anchor: QPointF | None)
        self._dragging_tool = False
        self._right_drag_last_y = None
        # zoom por scroll e por arraste com botao direito sao tratados de
        # forma totalmente propria (nao usam o scaleBy padrao do PyQtGraph):
        # com setAspectLocked(True), o scaleBy nativo recalcula o range
        # combinando a correcao de aspecto a cada chamada, o que causava
        # zoom instavel/errático nesta carta. Aqui o fator de zoom e sempre
        # aplicado via SmithChartView.set_zoom_factor, que recalcula o
        # enquadramento do zero a partir de self.base_xrange/base_yrange —
        # deterministico e sem deriva.

    def wheelEvent(self, ev, axis=None):
        if self.on_wheel_zoom is not None:
            mask = self.state['mouseEnabled']
            if not any(mask):
                ev.ignore()
                return
            scale_factor = 1.02 ** (ev.delta() * self.state['wheelScaleFactor'])
            # o ponto sob o cursor fica parado durante o zoom pela roda
            self.on_wheel_zoom(scale_factor, self.mapSceneToView(ev.scenePos()))
            ev.accept()
            return
        super().wheelEvent(ev, axis)

    def mouseClickEvent(self, ev):
        if ev.button() == Qt.LeftButton and self.on_left_click is not None:
            view_pos = self.mapSceneToView(ev.scenePos())
            handled = self.on_left_click(view_pos, ev.scenePos())
            if handled:
                ev.accept()
                return
        super().mouseClickEvent(ev)

    def mouseDragEvent(self, ev, axis=None):
        if ev.button() == Qt.RightButton and self.on_wheel_zoom is not None:
            ev.accept()
            if ev.isStart():
                self._right_drag_last_y = ev.buttonDownScreenPos().y()
            last_y = self._right_drag_last_y if self._right_drag_last_y is not None else ev.screenPos().y()
            dy = ev.screenPos().y() - last_y
            self._right_drag_last_y = ev.screenPos().y()
            # mesma escala de sensibilidade usada no scroll (wheelScaleFactor)
            scale_factor = 1.02 ** (-dy * 8 * self.state['wheelScaleFactor'])
            self.on_wheel_zoom(scale_factor)
            if ev.isFinish():
                self._right_drag_last_y = None
            return

        if ev.button() != Qt.LeftButton or self.on_drag_start is None:
            super().mouseDragEvent(ev, axis)
            return

        if ev.isStart():
            view_pos = self.mapSceneToView(ev.scenePos())
            self._dragging_tool = bool(self.on_drag_start(view_pos))

        if self._dragging_tool:
            ev.accept()
            view_pos = self.mapSceneToView(ev.scenePos())
            if ev.isFinish():
                if self.on_drag_end is not None:
                    self.on_drag_end(view_pos)
                self._dragging_tool = False
            elif self.on_drag_move is not None:
                self.on_drag_move(view_pos)
            return

        super().mouseDragEvent(ev, axis)
