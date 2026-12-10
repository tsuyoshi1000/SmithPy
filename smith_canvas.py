"""Carta de Smith interativa renderizada com PyQtGraph.

Substitui a antiga `SmithChartCanvas` (baseada em matplotlib). A matematica
de RF vive em `smith_math.py`; este modulo cuida apenas de desenho e
interacao (equivalente a `draw_chart` + todas as ferramentas `plot_*`/`_ds_*`
da versao anterior).
"""

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Qt, QPointF, QTimer
from PySide6.QtGui import QColor

import smith_math as sm
from smith_items import (RotatedTextItem, SmithViewBox, DeletableGroup, make_arrow,
                          make_hatched_circle, curve_hit_test, direction_to_arrow_angle_deg)


_HA_TO_X = {'left': 0.0, 'center': 0.5, 'right': 1.0}
_VA_TO_Y = {'top': 0.0, 'center': 0.5, 'bottom': 1.0}


def _fmt_complex(w):
    """0.8000 - j2.6708 (mesmo formato r ± jx do resto do programa)."""
    return f"{np.real(w):.4f} {'+' if np.imag(w) >= 0 else '-'} j{abs(np.imag(w)):.4f}"


def _fmt_j(b):
    """Susceptancia/reatancia pura: -j3.1708 (e nao j-3.1708)."""
    return f"{'+' if b >= 0 else '-'}j{abs(b):.4f}"


class SmithChartView(pg.PlotWidget):

    def __init__(self, parent=None):
        self._vb = SmithViewBox()
        super().__init__(parent=parent, viewBox=self._vb, background='w')

        self.setAntialiasing(True)
        pi = self.getPlotItem()
        pi.hideAxis('bottom')
        pi.hideAxis('left')
        pi.showGrid(x=False, y=False)
        pi.setMenuEnabled(False)
        self._vb.setAspectLocked(True, ratio=1)
        self._vb.setMouseEnabled(x=True, y=True)
        self._vb.disableAutoRange()

        # registro de todos os itens graficos adicionados (estaticos + dinamicos)
        self._all_items = []

        # estado de zoom / limites base
        self.zoom_factor = 1.0
        self.base_xrange = None
        self.base_yrange = None

        # callbacks injetados pela MainWindow
        self.coord_callback = None
        self.angle_result_callback = None
        self.zoom_changed_callback = None  # notificado quando o zoom muda (inclusive via scroll do mouse)

        # resultados numericos lidos pela MainWindow (mesmos nomes de antes)
        self._reset_results()

        self.last_gamma = None
        self.last_z = None

        # grupos de artefatos removiveis (modo apagar)
        self._groups = {}
        self._group_counter = 0
        self.erase_mode_enabled = False
        self.vertical_tool_enabled = False
        self._vertical_group_id = None

        # ferramenta de angulo
        self.angle_tool_enabled = False
        self.angle_deg = [45.0, -45.0]
        self.angle_colors = ('indigo', 'red')
        self.angle_names = ('Referência', 'Alvo')
        self.angle_direction = 'gerador'
        self._angle_line_ext = 1.3
        self._angle_pick_tol_deg = 6.0
        self._angle_items = [None, None, None, None]  # linha0, label0, linha1, label1
        self._angle_drag_idx = None

        # linhas guia verticais (SWR)
        self._vguide_group_id = None

        # posicoes verticais das 4 fileiras de escala (preenchidas em draw_chart)
        self.swr_scale_y = None
        self.scale2_y = None
        self.scale3_y = None
        self.scale4_y = None

        self._vb.on_left_click = self._on_left_click
        self._vb.on_drag_start = self._on_drag_start
        self._vb.on_drag_move = self._on_drag_move
        self._vb.on_drag_end = self._on_drag_end
        self._vb.on_wheel_zoom = self._on_wheel_zoom
        self.scene().sigMouseMoved.connect(self._on_mouse_moved)

        # reescala de fonte dos rotulos conforme o zoom (equivalente ao
        # _get_scaled_text_size/_update_scaled_texts da versao matplotlib)
        self._text_rescale_timer = QTimer(self)
        self._text_rescale_timer.setSingleShot(True)
        self._text_rescale_timer.timeout.connect(self._apply_text_rescale)
        self._last_text_scale = None
        self._vb.sigRangeChanged.connect(lambda *_: self._schedule_text_rescale())

        self.draw_chart()

    # ------------------------------------------------------------------
    # helpers de baixo nivel
    # ------------------------------------------------------------------

    def _add_item(self, item, group_id=None):
        self._vb.addItem(item)
        self._all_items.append(item)
        if group_id is not None:
            self._groups[group_id].add(item)
        return item

    def _new_group(self, prefix='plot'):
        self._group_counter += 1
        group_id = f"{prefix}_{self._group_counter}"
        self._groups[group_id] = DeletableGroup(group_id)
        return group_id

    def _add_curve(self, xs, ys, color='black', width=0.8, dashed=False, zvalue=0, group_id=None,
                   connect='all'):
        pen = pg.mkPen(color, width=width, style=(Qt.DashLine if dashed else Qt.SolidLine))
        item = pg.PlotCurveItem(x=np.asarray(xs, dtype=float), y=np.asarray(ys, dtype=float),
                                 pen=pen, antialias=True, connect=connect)
        item.setZValue(zvalue)
        return self._add_item(item, group_id)

    def _add_multi_curve(self, segments, color='black', width=0.8, dashed=False, zvalue=0, group_id=None):
        """Desenha varios segmentos desconectados como UM UNICO PlotCurveItem.
        PyQtGraph invalida o cache de bounding-box/dataBounds de cada
        PlotCurveItem a cada pan/zoom (`viewTransformChanged` ->
        `invalidateBounds`); com ~1500 itens separados isso tornava o arraste
        da carta lento (bounding-rect recalculado, via nanmin/nanmax, para cada
        item a cada frame). Manter poucos itens grandes em vez de muitos
        pequenos remove esse custo por item, na pratica o gargalo real de
        performance ao mover a carta.

        Os segmentos sao separados por um array `connect` (1 = liga o ponto ao
        seguinte, 0 = "levanta a caneta" no fim de cada segmento), e nao por
        NaN: coordenadas NaN quebravam a exportacao SVG (a grade sumia, e o
        SVGExporter do PyQtGraph falhava). `segments` e uma lista de (xs, ys)."""
        if not segments:
            return None
        xs_parts, ys_parts, connect_parts = [], [], []
        for xs, ys in segments:
            xs = np.asarray(xs, dtype=float)
            ys = np.asarray(ys, dtype=float)
            keep = np.isfinite(xs) & np.isfinite(ys)
            xs, ys = xs[keep], ys[keep]
            if xs.size == 0:
                continue
            link = np.ones(xs.size, dtype=np.int32)
            link[-1] = 0
            xs_parts.append(xs)
            ys_parts.append(ys)
            connect_parts.append(link)
        if not xs_parts:
            return None
        return self._add_curve(np.concatenate(xs_parts), np.concatenate(ys_parts), color=color,
                                width=width, dashed=dashed, zvalue=zvalue, group_id=group_id,
                                connect=np.concatenate(connect_parts))

    def _add_point(self, x, y, color='black', size=7, symbol='o', zvalue=5, group_id=None):
        item = pg.ScatterPlotItem([x], [y], pen=pg.mkPen(color), brush=pg.mkBrush(color),
                                   size=size, symbol=symbol)
        item.setZValue(zvalue)
        return self._add_item(item, group_id)

    def _add_text(self, x, y, text, color='black', bg=None, font_size=8, ha='center', va='center',
                  angle=0.0, bold=False, zvalue=6, group_id=None):
        anchor = (_HA_TO_X.get(ha, 0.5), _VA_TO_Y.get(va, 0.5))
        item = RotatedTextItem(text, color=color, bg=bg, font_size=font_size, angle=angle,
                                anchor=anchor, bold=bold)
        item.setPos(QPointF(x, y))
        item.setZValue(zvalue)
        return self._add_item(item, group_id)

    def _legend(self, group_id, kind, color, label, sample=None):
        """Registra um elemento do grupo na legenda de cores da exportacao."""
        group = self._groups.get(group_id)
        if group is not None:
            group.legend.append((kind, color, label, sample))

    # escalas fixas da carta (sempre presentes), para a legenda da exportacao
    STATIC_LEGEND = (
        ('point', 'green', 'Centro da carta (Γ = 0, carga casada)', None),
        ('text', 'black', 'Valores de r e x (círculos de resistência e arcos de reatância)', '0.5'),
        ('text', 'red', 'Ângulo do coeficiente de reflexão ∠Γ, em graus', '90°'),
        ('text', 'blue', 'Ângulo do coeficiente de transmissão ∠τ, em graus', '45°'),
        ('text', 'purple', 'Comprimento de onda rumo ao gerador (sentido horário)', '0.10λ'),
        ('text', 'green', 'Comprimento de onda rumo à carga (sentido anti-horário)', '0.10λ'),
    )

    def legend_entries(self):
        """Elementos desenhados agora na carta, na ordem em que foram criados,
        sem repeticoes: [(tipo, cor, descricao, amostra), ...]."""
        entries = []
        for group in self._groups.values():
            entries.extend(group.legend)
        if self.angle_tool_enabled:
            entries.append(('dashed', self.angle_colors[0], 'Ferramenta de ângulo: reta de referência', None))
            entries.append(('dashed', self.angle_colors[1], 'Ferramenta de ângulo: reta alvo', None))
        unique = []
        for e in entries:
            if e not in unique:
                unique.append(e)
        return unique

    def _remove_item(self, item):
        try:
            self._vb.removeItem(item)
        except Exception:
            pass
        if item in self._all_items:
            self._all_items.remove(item)

    def _remove_group(self, group_id):
        group = self._groups.pop(group_id, None)
        if group is None:
            return False
        for item in group.members:
            self._remove_item(item)
        return True

    def _clear_all(self):
        for item in list(self._all_items):
            self._remove_item(item)
        self._groups.clear()
        self._all_items = []

    # ------------------------------------------------------------------
    # carta estatica
    # ------------------------------------------------------------------

    def _reset_results(self):
        """Apaga os resultados guardados para a MainWindow. Chamado ao criar a
        carta e em todo redesenho: sem isso, depois de Resetar (ou de um novo
        Zc), os paineis voltavam a mostrar Zent, Vmax/Vmin etc. da carga antiga."""
        self._res_gamma = None
        self._res_swr = None
        self._res_lambda = None
        self._res_zent = None
        self._res_vm = None
        self._res_lossy = None
        self._res_toco = None
        self._res_toco_is_parallel = None
        self._ds_step_text = None

    def draw_chart(self):
        self._clear_all()
        self._reset_results()
        self.last_gamma = None
        self.last_z = None

        theta_full = np.linspace(0, 2 * np.pi, 1200)

        # circulo externo
        self._add_curve(np.cos(theta_full), np.sin(theta_full), color='black', width=1.2, zvalue=4)

        # ponto central (Gamma = 0)
        self._add_point(0, 0, color='green', size=8, zvalue=5)

        r_values_major = [0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1, 1.2, 1.4,
                           1.6, 1.8, 2, 3, 4, 5, 10, 20, 50]
        r_values_minor = [
            0.05, 0.1, 0.15, 0.25, 0.35, 0.45, 0.55, 0.65, 0.75, 0.85, 0.95,
            1.1, 1.3, 1.5, 1.7, 1.9, 2.5, 3.5, 4.5, 7, 8, 9
        ]
        x_values_major = [0.2, 0.4, 0.6, 0.8, 1, 1.2, 1.4, 1.6, 1.8, 2, 3, 4, 5, 10, 20, 50]
        x_values_minor = [
            0.05, 0.1, 0.15, 0.25, 0.3, 0.35, 0.45, 0.5, 0.55, 0.65, 0.7, 0.75, 0.85,
            0.9, 0.95, 1.1, 1.3, 1.5, 1.7, 1.9, 2.2, 2.4, 2.6, 2.8,
            3.0, 3.5, 4.0, 4.5, 5.0, 6, 7, 8, 9, 10, 12, 14, 16, 18, 20, 30, 40, 50
        ]

        x_range = np.linspace(-50, 50, 4000)
        r_range = np.linspace(0, 50, 4000)

        r_minor_segments = []
        for r in r_values_minor:
            z = r + 1j * x_range
            gamma = sm.gamma_from_z(z)
            r_minor_segments.append((np.real(gamma), np.imag(gamma)))
        self._add_multi_curve(r_minor_segments, color='black', width=0.3, zvalue=1)

        r_major_segments = []
        for r in r_values_major:
            z = r + 1j * x_range
            gamma = sm.gamma_from_z(z)
            r_major_segments.append((np.real(gamma), np.imag(gamma)))
            if r != 0:
                gamma0 = sm.gamma_from_z(complex(r, 0))
                self._add_text(np.real(gamma0), 0.02, f"{r}", color='black', bg='yellow',
                                font_size=5, ha='right', va='top', zvalue=6)
        self._add_multi_curve(r_major_segments, color='black', width=0.8, zvalue=2)

        x_minor_segments = []
        for x in x_values_minor:
            for sign in (1, -1):
                z = r_range + 1j * sign * x
                gamma = sm.gamma_from_z(z)
                x_minor_segments.append((np.real(gamma), np.imag(gamma)))
        self._add_multi_curve(x_minor_segments, color='black', width=0.3, zvalue=1)

        def _label_position_for_reactance(x_val, sign=1):
            r_tests = [0.05, 0.1, 0.2, 0.5, 1.0, 2.0]
            for r_t in r_tests:
                zt = r_t + 1j * (sign * x_val)
                gt = sm.gamma_from_z(zt)
                if np.abs(gt) < 0.99:
                    return np.angle(gt), np.abs(gt)
            zt = 0 + 1j * (sign * x_val)
            gt = sm.gamma_from_z(zt)
            return np.angle(gt), np.abs(gt)

        x_major_segments = []
        for x in x_values_major:
            for sign in (1, -1):
                z = r_range + 1j * sign * x
                gamma = sm.gamma_from_z(z)
                x_major_segments.append((np.real(gamma), np.imag(gamma)))

            ang_p, mag_p = _label_position_for_reactance(x, sign=1)
            label_radius_p = max(0.95, mag_p + 0.02)
            pos_p = label_radius_p * np.exp(1j * ang_p)
            self._add_text(np.real(pos_p), np.imag(pos_p), f"{x}j", color='black', bg='yellow',
                            font_size=6, ha='right', va='center', zvalue=6)

            ang_n, mag_n = _label_position_for_reactance(x, sign=-1)
            label_radius_n = max(0.95, mag_n + 0.02)
            pos_n = label_radius_n * np.exp(1j * ang_n)
            self._add_text(np.real(pos_n), np.imag(pos_n), f"-{x}j", color='black', bg='yellow',
                            font_size=6, ha='right', va='center', zvalue=6)
        self._add_multi_curve(x_major_segments, color='black', width=0.8, zvalue=2)

        # eixo horizontal principal
        self._add_curve([-1, 1], [0, 0], color='blue', width=0.8, zvalue=3)

        # escala angular externa
        r_gamma_text = 1.03
        r_separator = 1.06
        r_separator_2 = 1.12
        r_tau_text = 1.09
        r_mid = (r_gamma_text + r_tau_text) / 2
        tick_half_length = 0.007
        r_tick_inner = r_mid - tick_half_length
        r_tick_outer = r_mid + tick_half_length

        self._add_curve(r_separator * np.cos(theta_full), r_separator * np.sin(theta_full),
                         color='orange', width=0.6, dashed=True, zvalue=5)
        self._add_curve(r_separator_2 * np.cos(theta_full), r_separator_2 * np.sin(theta_full),
                         color='black', width=0.6, zvalue=5)

        angle_tick_segments = []
        for deg in range(-180, 180, 2):
            rad = np.deg2rad(deg)
            angle_tick_segments.append((
                [r_tick_inner * np.cos(rad), r_tick_outer * np.cos(rad)],
                [r_tick_inner * np.sin(rad), r_tick_outer * np.sin(rad)],
            ))
        self._add_multi_curve(angle_tick_segments, color='orange', width=0.6, zvalue=3)

        def _tangential_rotation(rad, offset_deg=90):
            deg = np.degrees(rad) + offset_deg
            deg = ((deg + 180) % 360) - 180
            if deg > 90:
                deg -= 180
            if deg <= -90:
                deg += 180
            return deg

        for deg in range(-180, 180, 10):
            rad = np.deg2rad(deg)
            gamma = np.exp(1j * rad)
            angle_gamma = deg
            tau = 1 + gamma
            angle_tau = np.rad2deg(np.angle(tau))
            rot = _tangential_rotation(rad)

            self._add_text(r_gamma_text * np.cos(rad), r_gamma_text * np.sin(rad),
                            f"{angle_gamma:.0f}°", color='red', font_size=7, angle=rot, zvalue=6)
            self._add_text(r_tau_text * np.cos(rad), r_tau_text * np.sin(rad),
                            f"{angle_tau:.0f}°", color='blue', font_size=6, angle=rot, zvalue=6)

        # escala lambda (anel roxo, sentido horario a partir do oeste)
        r_lambda = r_separator_2 + 0.06
        self.r_lambda = r_lambda
        self._add_curve(r_lambda * np.cos(theta_full), r_lambda * np.sin(theta_full),
                         color='purple', width=0.6, dashed=True, zvalue=4)

        f_ticks = np.arange(0.0, 0.498 + 1e-12, 0.002)
        mark_len = r_tick_outer - r_tick_inner
        half_len = mark_len / 2.0
        tick_inner = r_lambda - half_len
        tick_outer = r_lambda + half_len
        lambda_tick_segments = []
        for f in f_ticks:
            rad = np.pi - 4 * np.pi * f
            lambda_tick_segments.append((
                [tick_inner * np.cos(rad), tick_outer * np.cos(rad)],
                [tick_inner * np.sin(rad), tick_outer * np.sin(rad)],
            ))
        self._add_multi_curve(lambda_tick_segments, color='purple', width=0.6, zvalue=3)

        f_labels = np.arange(0.0, 0.498 + 1e-12, 0.01)
        label_r = r_lambda + 0.03
        for f in f_labels:
            rad = np.pi - 4 * np.pi * f
            rot_lab = _tangential_rotation(rad)
            self._add_text(label_r * np.cos(rad), label_r * np.sin(rad), f"{f:.2f}λ",
                            color='purple', font_size=6, angle=rot_lab, zvalue=6)

        r_lambda_ccw = r_separator_2 + (r_lambda - r_separator_2) * 0.5
        label_r_ccw = r_lambda_ccw - 0.002
        for f in np.arange(0.0, 0.498 + 1e-12, 0.01):
            rad = np.pi + 4 * np.pi * f
            rot_lab_ccw = _tangential_rotation(rad)
            self._add_text(label_r_ccw * np.cos(rad), label_r_ccw * np.sin(rad), f"{f:.2f}λ",
                            color='green', font_size=6, angle=rot_lab_ccw, zvalue=6)

        # fileiras de escala linear abaixo da carta
        self._draw_linear_scales()

        self._capture_base_range()
        self._apply_zoom()

        # os rotulos recem-criados nascem no tamanho base (ex.: 5-8pt),
        # nao no tamanho already-escalado pelo zoom atual; forca a reescala
        # agora (sem esperar o debounce) e sem deixar o guard de
        # "tamanho igual ao anterior" pular a aplicacao por engano
        self._last_text_scale = None
        self._apply_text_rescale()

    # ------------------------------------------------------------------
    # fileiras de escala linear (SWR/dBS, RETURN LOSS/P, RFL COEFF/TRANSM P, TRANSM E-I)
    # ------------------------------------------------------------------

    def _tick_row(self, y_base, values_major, values_minor, x_of_value, direction,
                  tick_h_major=0.024, tick_h_minor=0.014, label_fmt=None, color='black',
                  label_gap=0.008, font_size=7):
        """Desenha uma fileira de marcas (major com rotulo, minor sem rotulo)
        para cima (direction=+1) ou para baixo (direction=-1) a partir de y_base."""
        va = 'bottom' if direction > 0 else 'top'

        minor_segments = [
            ([x_of_value(v), x_of_value(v)], [y_base, y_base + direction * tick_h_minor])
            for v in values_minor
        ]
        self._add_multi_curve(minor_segments, color=color, width=0.6, dashed=True, zvalue=5)

        major_segments = []
        for v in values_major:
            x = x_of_value(v)
            major_segments.append(([x, x], [y_base, y_base + direction * tick_h_major]))
            label = label_fmt(v) if label_fmt else (f"{int(v)}" if float(v).is_integer() else f"{v:.1f}")
            y_txt = y_base + direction * (tick_h_major + label_gap)
            self._add_text(x, y_txt, label, color=color, font_size=font_size, va=va, zvalue=6)
        self._add_multi_curve(major_segments, color=color, width=0.75, zvalue=6)

    def _draw_linear_scales(self):
        tick_h_major = 0.024
        tick_h_minor = 0.014

        # ---- linha 1: SWR/dBS (esquerda) e ATTEN/S.W.R.LOSS (direita) ----
        y_swr = -1.36
        self.swr_scale_y = y_swr

        self._add_curve([0.0, -1.0], [y_swr, y_swr], color='black', width=0.8, zvalue=4)
        self._add_curve([0.0, 1.0], [y_swr, y_swr], color='black', width=0.8, zvalue=4)

        swr_values = [100.0, 40.0, 20.0, 10.0, 5.0, 4.0, 3.0, 2.5, 2.0, 1.8, 1.6, 1.4, 1.2, 1.1]
        swr_minor_values = [30, 18.0, 16.0, 14.0, 12.0, 9.0, 8.0, 7.0, 6.0, 4.5, 3.8, 3.6,
                             3.4, 3.2, 2.9, 2.8, 2.7, 2.6, 2.4, 2.3, 2.2,
                             2.1, 1.9, 1.7, 1.5, 1.3, 1.15]
        self._tick_row(y_swr, swr_values, swr_minor_values,
                        lambda swr: -sm.gamma_mag_from_swr(swr), +1, tick_h_major, tick_h_minor)

        dbs_values = [40.0, 30.0, 20.0, 15.0, 10.0, 8.0, 6.0, 5.0, 4.0, 3.0, 2.0, 1.0]
        dbs_minor_values = [28.0, 26.0, 24.0, 22.0, 19.0, 18.0, 17.0, 16.0, 14.0, 13.0, 12.0, 11.0, 9.0, 7.0, 5.5, 4.5,
                             3.5, 2.5, 1.5, 0.5]
        self._tick_row(y_swr, dbs_values, dbs_minor_values,
                        lambda dbs: -sm.gamma_mag_from_swr(sm.swr_from_dbs(dbs)), -1, tick_h_major, tick_h_minor)

        atten_major = [15.0, 10.0, 7.0, 5.0, 4.0, 3.0, 2.0, 1.0]
        atten_minor = [14.0, 13.0, 12.0, 11.0, 9.5, 9.0, 8.5, 8.0, 7.5, 6.5, 6.0, 5.5,
                       4.8, 4.6, 4.4, 4.2, 3.8, 3.6, 3.4, 3.2, 2.8, 2.6, 2.4, 2.2,
                       1.8, 1.6, 1.4, 1.2, 0.8, 0.6, 0.4, 0.2]
        self._tick_row(y_swr, atten_major, atten_minor,
                        lambda att: sm.gamma_mag_from_attenuation_db(att), +1, tick_h_major, tick_h_minor)

        loss_major = [1.1, 1.2, 1.3, 1.4, 1.6, 1.8, 2.0, 3.0, 4.0, 5.0, 10.0, 20.0]
        loss_minor = [1.02, 1.04, 1.06, 1.08, 1.12, 1.14, 1.16, 1.18,
                      1.25, 1.35, 1.5, 1.7, 1.9, 2.2, 2.4, 2.6, 2.8,
                      3.5, 4.5, 6.0, 7.0, 8.0, 9.0, 15.0, 40.0]
        self._tick_row(y_swr, loss_major, loss_minor,
                        lambda loss: sm.gamma_mag_from_swr_loss_coefficient(loss), -1, tick_h_major, tick_h_minor)

        # extremidades (infinito) e titulos
        self._add_curve([1.0, 1.0], [y_swr, y_swr - tick_h_major], color='black', width=0.8, zvalue=6)
        self._add_text(1.0, y_swr - tick_h_major - 0.008, "∞", color='black', font_size=7, va='top')
        self._add_text(1.06, y_swr + tick_h_major + 0.008, "ATTEN. (dB)", color='black', font_size=8, ha='left', va='bottom')
        self._add_text(1.06, y_swr - tick_h_major - 0.008, "S.W.R. LOSS COEFF.", color='black', font_size=8, ha='left', va='top')

        self._add_curve([-1.0, -1.0], [y_swr, y_swr + tick_h_major], color='black', width=0.8, zvalue=6)
        self._add_text(-1.0, y_swr + tick_h_major + 0.008, "∞", color='black', font_size=7, va='bottom')
        self._add_text(-1.06, y_swr + tick_h_major + 0.008, "SWR", color='black', font_size=8, ha='right', va='bottom')
        self._add_text(-1.06, y_swr - tick_h_major - 0.008, "dBS", color='black', font_size=8, ha='right', va='top')

        # ---- linha 2: RETURN LOSS/P (esq) e RFL.LOSS/S.W.PEAK (dir) ----
        y_scale2 = y_swr - 0.16
        self.scale2_y = y_scale2

        self._add_curve([0.0, -1.0], [y_scale2, y_scale2], color='black', width=0.8, zvalue=4)

        rl_major = [0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0, 12.0, 14.0, 20.0, 30.0]
        rl_minor = [0.2, 0.4, 0.6, 0.8, 1.2, 1.4, 1.6, 1.8,
                    2.2, 2.4, 2.6, 2.8, 3.2, 3.4, 3.6, 3.8,
                    4.2, 4.4, 4.6, 4.8, 5.5, 6.5, 7.5, 8.5,
                    9.5, 11.0, 13.0, 15.0, 16.0, 17.0, 18.0, 19.0, 22.0, 24.0, 26.0, 28.0]
        self._tick_row(y_scale2, rl_major, rl_minor,
                        lambda rl: -sm.gamma_mag_from_return_loss_db(rl), +1, tick_h_major, tick_h_minor)
        self._add_text(0.0, y_scale2 + tick_h_major + 0.008, "∞", color='black', font_size=7, va='bottom')

        p_major = [1.0, 0.9, 0.8, 0.7, 0.6, 0.5, 0.4, 0.3, 0.2, 0.1, 0.05, 0.01]
        p_minor = [0.95, 0.85, 0.75, 0.65, 0.55, 0.48, 0.46, 0.44, 0.42, 0.38, 0.36, 0.34, 0.32,
                   0.28, 0.26, 0.24, 0.22, 0.18, 0.16, 0.14, 0.12, 0.09,
                   0.08, 0.07, 0.06, 0.04, 0.03, 0.02, 0.005]

        def _p_label(p):
            if p == 0.0:
                return "0"
            if p >= 0.1:
                return f"{p:.1f}"
            return f"{p:.2f}".rstrip('0').rstrip('.')

        self._tick_row(y_scale2, p_major, p_minor,
                        lambda p: -sm.gamma_mag_from_reflection_coefficient_power(p), -1,
                        tick_h_major, tick_h_minor, label_fmt=_p_label)

        self._add_text(-1.06, y_scale2 + tick_h_major + 0.008, "RETURN LOSS [dB]", color='black', font_size=8, ha='right', va='bottom')
        self._add_text(-1.06, y_scale2 - tick_h_major - 0.008, "REFLECTION COEFFICIENT, P", color='black', font_size=8, ha='right', va='top')

        # lado direito da linha 2
        self._add_curve([0.0, 1.0], [y_scale2, y_scale2], color='black', width=0.8, zvalue=4)

        rfl_major = [0.1, 0.2, 0.4, 0.6, 0.8, 1.0, 1.5, 2.0, 3.0, 4.0, 5.0, 6.0, 10.0, 15.0]
        rfl_minor = [0.02, 0.04, 0.06, 0.08, 0.15, 0.3, 0.5, 0.7, 0.9, 1.1, 1.2, 1.3, 1.4, 1.6, 1.7, 1.8, 1.9, 2.2, 2.4,
                     2.6, 2.8, 3.2, 3.4, 3.6, 3.8, 4.5, 5.5, 6.0, 7.0, 8.0, 9.0]
        self._add_text(0.02, y_scale2 + tick_h_major + 0.008, "0", color='black', font_size=7, ha='left', va='bottom')

        def _rfl_x(rfl):
            return np.sqrt(max(0.0, 1.0 - 10.0 ** (-rfl / 10.0)))

        self._tick_row(y_scale2, rfl_major, rfl_minor, _rfl_x, +1, tick_h_major, tick_h_minor)
        self._add_text(1.0, y_scale2 + tick_h_major + 0.008, "∞", color='black', font_size=7, va='bottom')

        peak_major = [1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 1.8, 1.9, 2.0, 2.5, 3.0, 4.0, 5.0, 10.0]
        peak_minor = [1.02, 1.04, 1.06, 1.08, 1.12, 1.14, 1.16, 1.18, 1.22, 1.24, 1.26, 1.28, 1.32, 1.34, 1.36, 1.38,
                      1.42, 1.44, 1.46, 1.48, 1.55, 1.65, 1.75, 1.85, 1.95, 2.1, 2.2, 2.3, 2.4, 2.6, 2.7, 2.8, 2.9,
                      3.2, 3.4, 3.6, 3.8, 4.5, 6.0, 7.0, 8.0, 9.0, 100.0]

        def _peak_x(peak):
            return max(0.0, min(1.0, (peak * peak - 1.0) / (peak * peak + 1.0)))

        peak_minor_segments = [
            ([_peak_x(v), _peak_x(v)], [y_scale2, y_scale2 - tick_h_minor]) for v in peak_minor
        ]
        self._add_multi_curve(peak_minor_segments, color='black', width=0.6, dashed=True, zvalue=5)

        peak_major_segments = []
        for v in peak_major:
            x = _peak_x(v)
            peak_major_segments.append(([x, x], [y_scale2, y_scale2 - tick_h_major]))
            label = f"{int(v)}" if float(v).is_integer() else f"{v:.1f}"
            x_lbl = x + 0.02 if abs(x) < 1e-9 else x
            self._add_text(x_lbl, y_scale2 - tick_h_major - 0.008, label, color='black', font_size=7, va='top')
        self._add_multi_curve(peak_major_segments, color='black', width=0.75, zvalue=6)
        self._add_text(1.0, y_scale2 - tick_h_major - 0.008, "∞", color='black', font_size=7, va='top')

        self._add_text(1.06, y_scale2 + tick_h_major + 0.008, "RFL. LOSS [dB]", color='black', font_size=8, ha='left', va='bottom')
        self._add_text(1.06, y_scale2 - tick_h_major - 0.008, "S.W. PEAK (CONST. P)", color='black', font_size=8, ha='left', va='top')

        # ---- linha 3: RFL. COEFF (esq) / TRANSM. COEFF P (dir), so parte superior ----
        y_scale3 = y_scale2 - 0.16
        self.scale3_y = y_scale3

        self._add_curve([0.0, -1.0], [y_scale3, y_scale3], color='black', width=0.8, zvalue=4)
        self._add_curve([0.0, 1.0], [y_scale3, y_scale3], color='black', width=0.8, zvalue=4)

        g_major = [1.0, 0.9, 0.8, 0.7, 0.6, 0.5, 0.4, 0.3, 0.2, 0.1, 0.05]
        g_minor = [0.02, 0.04, 0.06, 0.08, 0.12, 0.14, 0.16, 0.18, 0.22, 0.24, 0.26, 0.28, 0.32, 0.34, 0.36, 0.38,
                   0.42, 0.44, 0.46, 0.48, 0.52, 0.54, 0.56, 0.58, 0.62, 0.64, 0.66, 0.68, 0.72, 0.74, 0.76, 0.78,
                   0.82, 0.84, 0.86, 0.88, 0.92, 0.94, 0.96, 0.98]

        def _g_label(g):
            if g == 0.0:
                return "0"
            if g >= 0.1:
                return f"{g:.1f}"
            return f"{g:.2f}".rstrip('0').rstrip('.')

        self._tick_row(y_scale3, g_major, g_minor, lambda g: -g, +1, tick_h_major, tick_h_minor, label_fmt=_g_label)

        tp_major = [0.99, 0.95, 0.9, 0.8, 0.7, 0.6, 0.5, 0.4, 0.3, 0.2, 0.1, 0.0]
        tp_minor = [0.995, 0.98, 0.97, 0.96, 0.94, 0.93, 0.92, 0.91, 0.85, 0.75, 0.65,
                    0.55, 0.45, 0.35, 0.25, 0.15, 0.05]

        def _tp_label(p):
            if p == 0.0:
                return "0"
            if p > 0.9:
                return f"{p:.2f}"
            return f"{p:.1f}".rstrip('0').rstrip('.')

        self._tick_row(y_scale3, tp_major, tp_minor,
                        lambda p: np.sqrt(max(0.0, 1.0 - p)), +1, tick_h_major, tick_h_minor, label_fmt=_tp_label)

        self._add_text(-1.06, y_scale3 + tick_h_major + 0.008, "RFL. COEFF, E OR I", color='black', font_size=8, ha='right', va='bottom')
        self._add_text(1.06, y_scale3 + tick_h_major + 0.008, "TRANSM. COEFF, P", color='black', font_size=8, ha='left', va='bottom')

        # ---- linha 4 (unica): TRANSM. COEFF, E OR I ----
        y_scale4 = y_scale3 - 0.08
        self.scale4_y = y_scale4
        self._add_curve([-1.0, 1.0], [y_scale4, y_scale4], color='black', width=0.8, zvalue=4)

        v_major = [round(0.1 * i, 1) for i in range(0, 21)]
        v_minor = [v for i in range(0, 20) for v in (round(0.1 * i + 0.02, 2), round(0.1 * i + 0.04, 2),
                                                       round(0.1 * i + 0.06, 2), round(0.1 * i + 0.08, 2))]

        v_minor_segments = [
            ([v - 1.0, v - 1.0], [y_scale4, y_scale4 - tick_h_minor]) for v in v_minor
        ]
        self._add_multi_curve(v_minor_segments, color='black', width=0.6, dashed=True, zvalue=5)

        v_major_segments = []
        for v in v_major:
            x = v - 1.0
            v_major_segments.append(([x, x], [y_scale4, y_scale4 - tick_h_major]))
            label = f"{int(v)}" if float(v).is_integer() else f"{v:.1f}"
            self._add_text(x, y_scale4 - tick_h_major - 0.008, label, color='black', font_size=7, va='top')
        self._add_multi_curve(v_major_segments, color='black', width=0.75, zvalue=6)

        self._add_text(-1.06, y_scale4, "TRANSM. COEFF, E OR I", color='black', font_size=8, ha='right', va='center')

        # linha vertical central + seta + CENTER
        center_top = y_swr + tick_h_major + 0.03
        center_bottom = y_scale3
        self._add_curve([0.0, 0.0], [center_top, center_bottom], color='black', width=0.8, zvalue=7)
        arrow = make_arrow((0.0, y_scale3 - 0.028), angle_deg=-90, color='black')
        self._add_item(arrow)
        self._add_text(0.0, y_scale3 - 0.04, "CENTER", color='black', font_size=7, va='top')

    # ------------------------------------------------------------------
    # zoom
    # ------------------------------------------------------------------

    def _capture_base_range(self):
        # enquadramento com zoom 100%: a carta inteira, as escalas de baixo e
        # os rotulos do anel de comprimento de onda (raio ~1,21 + texto)
        self.base_xrange = (-1.27, 1.27)
        self.base_yrange = (self.scale4_y - 0.08, 1.27)

    def _apply_zoom(self, anchor=None, old_zoom=None):
        """Aplica self.zoom_factor a partir do enquadramento atual — o zoom
        nunca forca a carta de volta para o centro geometrico Gamma=0.

        Sem `anchor` (slider, botao direito), o centro da area visivel fica
        parado. Com `anchor` (posicao do cursor, na roda do mouse), e o ponto
        sob o cursor que fica parado: o centro se aproxima ou se afasta dele
        na mesma proporcao do zoom (fator old_zoom/zoom)."""
        if self.base_xrange is None:
            return
        x0, x1 = self.base_xrange
        y0, y1 = self.base_yrange

        if self.zoom_factor <= 1.0 + 1e-9:
            self._vb.setRange(xRange=(x0, x1), yRange=(y0, y1), padding=0)
            return

        base_w = x1 - x0
        base_h = y1 - y0
        half_w = base_w / (2.0 * self.zoom_factor)
        half_h = base_h / (2.0 * self.zoom_factor)

        (cx0, cx1), (cy0, cy1) = self._vb.viewRange()
        cx, cy = (cx0 + cx1) / 2.0, (cy0 + cy1) / 2.0
        if anchor is not None and old_zoom:
            k = old_zoom / self.zoom_factor
            cx = anchor.x() + (cx - anchor.x()) * k
            cy = anchor.y() + (cy - anchor.y()) * k
        self._vb.setRange(xRange=(cx - half_w, cx + half_w), yRange=(cy - half_h, cy + half_h), padding=0)

    def _get_text_scale(self):
        """Fator de escala dos rotulos para a largura visivel atual. Arredondado
        a passos de 0,02: evita reconstruir a fonte de ~300+ rotulos a cada
        micro-variacao de zoom durante um arraste continuo."""
        (x0, x1), _ = self._vb.viewRange()
        current_range = max(abs(x1 - x0), 1e-9)
        return round((2.0 / current_range) * 50.0) / 50.0

    @staticmethod
    def _scaled_font_size(base_size, scale):
        """Tamanho de um rotulo: proporcional ao tamanho com que foi criado
        (5 a 8 pt), com minimo legivel de 4 pt e maximo de ~4x o original."""
        size = max(4.0, min(base_size * scale, base_size * 25.0 / 6.0))
        return round(size * 2.0) / 2.0

    def _schedule_text_rescale(self):
        if not self._text_rescale_timer.isActive():
            self._text_rescale_timer.start(40)

    def _apply_text_rescale(self):
        scale = self._get_text_scale()
        # arraste puro (pan) muda o range mas nao a largura -> mesma escala;
        # evita percorrer ~300+ rotulos a toa a cada tick durante o arraste
        if self._last_text_scale is not None and abs(scale - self._last_text_scale) < 1e-9:
            return
        self._last_text_scale = scale
        for item in self._all_items:
            if isinstance(item, RotatedTextItem):
                item.set_font_size(self._scaled_font_size(item.base_font_size, scale))

    def set_zoom_factor(self, zoom_factor, anchor=None):
        """Ponto unico de mudanca de zoom (100% a 1000%). `anchor` e o ponto
        (coordenadas da carta) que deve ficar parado; None = centro da tela."""
        try:
            z = float(zoom_factor)
        except Exception:
            return
        z = max(1.0, min(z, 10.0))
        if abs(z - self.zoom_factor) < 1e-12:
            return
        old_zoom = self.zoom_factor
        self.zoom_factor = z
        self._apply_zoom(anchor, old_zoom)
        if self.zoom_changed_callback is not None:
            self.zoom_changed_callback(self.zoom_factor)

    def _on_wheel_zoom(self, scale_factor, anchor=None):
        """Zoom por scroll do mouse (anchor = ponto sob o cursor) ou arraste
        com botao direito (anchor = None): sempre passa por set_zoom_factor
        (mesmo caminho do slider), o que mantem o zoom deterministico — sem
        depender do scaleBy nativo do PyQtGraph, que com setAspectLocked(True)
        recalculava o range de forma instavel nesta carta."""
        if scale_factor <= 0:
            return
        self.set_zoom_factor(self.zoom_factor / scale_factor, anchor)

    # ------------------------------------------------------------------
    # hover / coordenadas
    # ------------------------------------------------------------------

    def format_smith_coordinates(self, x, y):
        gamma = complex(x, y)
        if abs(gamma) >= 1:
            return ""
        z = sm.z_from_gamma(gamma)
        r, x_im = np.real(z), np.imag(z)
        return f"z = {r:.3f} {'+' if x_im >= 0 else '-'} j{abs(x_im):.3f}"

    def _on_mouse_moved(self, scene_pos):
        if not self._vb.sceneBoundingRect().contains(scene_pos):
            if self.coord_callback is not None:
                self.coord_callback("z = —")
            return
        view_pos = self._vb.mapSceneToView(scene_pos)
        s = self.format_smith_coordinates(view_pos.x(), view_pos.y())
        if self.coord_callback is not None:
            self.coord_callback(s if s else "z = —")

    # ------------------------------------------------------------------
    # modo apagar / ferramenta de angulo — clique e arraste
    # ------------------------------------------------------------------

    def set_erase_mode_enabled(self, enabled):
        self.erase_mode_enabled = bool(enabled)

    def set_vertical_tool_enabled(self, enabled):
        self.vertical_tool_enabled = bool(enabled)
        if self.vertical_tool_enabled:
            if self.last_gamma is not None:
                self.plot_swr(self.last_gamma)
        else:
            self.clear_vertical_guides()

    def clear_vertical_guides(self):
        if self._vguide_group_id is not None:
            self._remove_group(self._vguide_group_id)
            self._vguide_group_id = None

    def draw_vertical_guides_for_swr(self, gamma=None):
        if gamma is None:
            gamma = self.last_gamma
        if gamma is None:
            self.clear_vertical_guides()
            return

        self.clear_vertical_guides()
        radius = abs(gamma)
        y_bottom = self.scale3_y if self.scale3_y is not None else self._vb.viewRange()[1][0]
        group_id = self._new_group('vertical')
        self._legend(group_id, 'dashed', 'deepskyblue', 'Guias dos parâmetros radiais (em ±|Γ|)')
        self._add_curve([-radius, -radius], [0.0, y_bottom], color='deepskyblue', width=1.2,
                         dashed=True, zvalue=8, group_id=group_id)
        self._add_curve([radius, radius], [0.0, y_bottom], color='deepskyblue', width=1.2,
                         dashed=True, zvalue=8, group_id=group_id)
        self._vguide_group_id = group_id

    def set_angle_tool_enabled(self, enabled):
        self.angle_tool_enabled = bool(enabled)
        if self.angle_tool_enabled:
            self._create_angle_lines()
        else:
            self._remove_angle_lines()

    def set_angle_direction(self, direction):
        self.angle_direction = direction
        self._update_angle_result()

    def _create_angle_lines(self):
        self._remove_angle_lines(notify=False)
        for i in range(2):
            ang = np.radians(self.angle_deg[i])
            x = self._angle_line_ext * np.cos(ang)
            y = self._angle_line_ext * np.sin(ang)
            line = self._add_curve([0.0, x], [0.0, y], color=self.angle_colors[i], width=1.8,
                                    dashed=True, zvalue=9)
            label = self._add_text(x, y, f" {self.angle_names[i]}", color=self.angle_colors[i],
                                    font_size=8, bold=True,
                                    ha=('left' if x >= 0 else 'right'),
                                    va=('bottom' if y >= 0 else 'top'), zvalue=10)
            self._angle_items[2 * i] = line
            self._angle_items[2 * i + 1] = label
        self._update_angle_result()

    def _remove_angle_lines(self, notify=True):
        for i, item in enumerate(self._angle_items):
            if item is not None:
                self._remove_item(item)
        self._angle_items = [None, None, None, None]
        if notify and self.angle_result_callback is not None:
            try:
                self.angle_result_callback("—", "—")
            except Exception:
                pass

    def _redraw_angle_line(self, idx):
        ang = np.radians(self.angle_deg[idx])
        x = self._angle_line_ext * np.cos(ang)
        y = self._angle_line_ext * np.sin(ang)
        line = self._angle_items[2 * idx]
        label = self._angle_items[2 * idx + 1]
        if line is not None:
            line.setData(x=[0.0, x], y=[0.0, y])
        if label is not None:
            label.setPos(QPointF(x, y))
            anchor = (0.0 if x >= 0 else 1.0, 1.0 if y >= 0 else 0.0)
            label.setAnchor(anchor)

    def _update_angle_result(self):
        a_ref, a_alvo = self.angle_deg[0], self.angle_deg[1]
        if self.angle_direction == 'gerador':
            diff = sm.clockwise_angle_diff(a_ref, a_alvo)
        else:
            diff = sm.clockwise_angle_diff(a_alvo, a_ref)
        length_lambda = diff / 720.0
        if self.angle_result_callback is not None:
            try:
                self.angle_result_callback(f"{diff:.2f}°", f"{length_lambda:.6f}λ")
            except Exception:
                pass

    def _on_left_click(self, view_pos, scene_pos):
        if self.erase_mode_enabled:
            return self._try_erase_at(scene_pos)
        return False

    def _try_erase_at(self, scene_pos):
        """Apaga o grupo mais recente que tenha uma linha ou um ponto a ate
        12 px do clique (curve_hit_test serve para os dois: um ponto e uma
        'curva' de um vertice so)."""
        for group_id, group in reversed(list(self._groups.items())):
            for item in group.members:
                if (isinstance(item, (pg.PlotCurveItem, pg.ScatterPlotItem))
                        and curve_hit_test(item, scene_pos, self._vb)):
                    self._remove_group(group_id)
                    return True
        return False

    def _on_drag_start(self, view_pos):
        if not self.angle_tool_enabled:
            return False
        mouse_r = np.hypot(view_pos.x(), view_pos.y())
        if mouse_r < 0.05:
            return False
        mouse_ang = np.degrees(np.arctan2(view_pos.y(), view_pos.x()))
        best_idx, best_diff = None, 1e9
        for i, ang in enumerate(self.angle_deg):
            diff = abs((mouse_ang - ang + 180.0) % 360.0 - 180.0)
            if diff < best_diff:
                best_diff, best_idx = diff, i
        if best_diff <= self._angle_pick_tol_deg:
            self._angle_drag_idx = best_idx
            return True
        return False

    def _on_drag_move(self, view_pos):
        if self._angle_drag_idx is None:
            return
        new_ang = np.degrees(np.arctan2(view_pos.y(), view_pos.x()))
        self.angle_deg[self._angle_drag_idx] = new_ang
        self._redraw_angle_line(self._angle_drag_idx)
        self._update_angle_result()

    def _on_drag_end(self, view_pos):
        self._angle_drag_idx = None

    # ------------------------------------------------------------------
    # ferramentas: impedancia / SWR / admitancia / lambda / Zent / Vmax-Vmin / linha com perdas
    # ------------------------------------------------------------------

    def plot_impedance(self, Z0, RL, XL):
        self.draw_chart()

        zL = (RL + 1j * XL) / Z0
        gamma = sm.gamma_from_z(zL)

        self.last_gamma = gamma
        self.last_z = zL

        # o ponto da carga tem grupo proprio: pode ser apagado (modo Apagar) e
        # entra na legenda da exportacao; apaga-lo nao esquece a carga (last_gamma)
        group_id = self._new_group('zc')
        self._legend(group_id, 'point', 'blue', 'Carga z_L (botão Zc)')
        self._add_point(np.real(gamma), np.imag(gamma), color='blue', size=8, symbol='o', zvalue=7,
                        group_id=group_id)

    def plot_swr(self, gamma=None):
        if gamma is None:
            gamma = self.last_gamma
        if gamma is None:
            self.clear_vertical_guides()
            return

        radius = abs(gamma)

        if getattr(self, '_swr_group_id', None) is not None:
            self._remove_group(self._swr_group_id)
        group_id = self._new_group('swr')
        self._swr_group_id = group_id
        self._legend(group_id, 'dashed', 'blue', 'Círculo de SWR (|Γ| constante)')

        theta = np.linspace(0, 2 * np.pi, 800)
        self._add_curve(radius * np.cos(theta), radius * np.sin(theta), color='blue', width=1.0,
                         dashed=True, zvalue=6, group_id=group_id)

        gamma_mag = abs(gamma)
        if gamma_mag < 1.0:
            self._res_swr = (gamma_mag, sm.swr_from_gamma(gamma))

        if self.vertical_tool_enabled:
            self.draw_vertical_guides_for_swr(gamma)
        else:
            self.clear_vertical_guides()

    VM_MAX_LISTED = 3  # acima disso, a interface mostra so os primeiros + a formula geral

    def compute_vmax_vmin(self, l_lambda):
        """Posicoes de Vmax (angulo de Gamma = 0) e Vmin (180 graus) ao longo de
        l_lambda, da carga rumo ao gerador. Os cruzamentos se repetem a cada
        360 graus (0,5 lambda), entao nao se gera a lista completa (que, para
        linhas muito longas, tinha milhoes de valores e travava a interface):
        guarda-se, para cada um, (quantidade, primeiro, ate VM_MAX_LISTED valores)."""
        if self.last_gamma is None:
            return None

        start_angle_deg = np.degrees(np.angle(self.last_gamma)) % 360.0
        rotation_total = float(l_lambda) * 720.0
        if not np.isfinite(rotation_total):
            return None

        def crossings(d_first):
            if rotation_total < d_first - 1e-9:
                return 0, d_first, []
            count = 1 + int(np.floor((rotation_total - d_first) / 360.0 + 1e-12))
            listed = [d_first + n * 360.0 for n in range(min(count, self.VM_MAX_LISTED))]
            return count, d_first, listed

        vmax = crossings(start_angle_deg % 360.0)
        vmin = crossings((start_angle_deg - 180.0) % 360.0)
        self._res_vm = (rotation_total, start_angle_deg, vmax, vmin)

    def compute_lambda(self, u, l, f):
        """Comprimento de onda e comprimento eletrico (nao desenha nada)."""
        lambda_val = u / f
        l_lambda = l / lambda_val
        l_graus = l_lambda * 720
        self._res_lambda = (lambda_val, l_lambda, l_graus)

    def plot_z_ent(self, l_lambda):
        if self.last_gamma is None:
            return

        angle_rad = np.radians(l_lambda * 720)
        original_angle = np.angle(self.last_gamma)
        original_radius = abs(self.last_gamma)
        new_angle = original_angle - angle_rad
        new_gamma = original_radius * np.exp(1j * new_angle)

        if getattr(self, '_z_ent_group_id', None) is not None:
            self._remove_group(self._z_ent_group_id)
        group_id = self._new_group('z_ent')
        self._z_ent_group_id = group_id
        self._legend(group_id, 'point', 'red', 'Impedância de entrada Zent')
        self._legend(group_id, 'line', 'red', 'Direção de Zent (rotação rumo ao gerador)')

        self._add_point(np.real(new_gamma), np.imag(new_gamma), color='red', size=7, zvalue=6, group_id=group_id)

        extension_factor = 1.18
        direction = extension_factor * np.exp(1j * new_angle)
        self._add_curve([0, np.real(direction)], [0, np.imag(direction)], color='red', width=1.2,
                         zvalue=6, group_id=group_id)

        z_ent_norm = sm.z_from_gamma(new_gamma)
        ang_deg = np.degrees(new_angle) % 360.0
        self._res_zent = (z_ent_norm, abs(new_gamma), ang_deg)

    def plot_lossy_reflection(self, z_m, alpha_np_m, beta_rad_m):
        if self.last_gamma is None:
            return

        gamma_l = self.last_gamma
        z_m = min(float(z_m), 100.0)
        alpha_np_m = float(alpha_np_m)
        beta_rad_m = float(beta_rad_m)

        if getattr(self, '_lossy_group_id', None) is not None:
            self._remove_group(self._lossy_group_id)
        group_id = self._new_group('gamma_lossy')
        self._lossy_group_id = group_id
        self._legend(group_id, 'line', 'crimson', 'Espiral Γ(z) da linha com perdas')
        self._legend(group_id, 'point', 'crimson', 'Γ(z) no fim do trecho com perdas')

        total_phase = 2.0 * abs(beta_rad_m) * abs(z_m)
        steps = int(min(8000, max(200, int(total_phase / (2 * np.pi) * 150) + 200)))
        z_vals = np.linspace(0.0, z_m, steps)
        gamma_vals = sm.lossy_line_gamma(gamma_l, alpha_np_m, beta_rad_m, z_vals)
        gamma_z = gamma_vals[-1]

        self._add_curve(np.real(gamma_vals), np.imag(gamma_vals), color='crimson', width=1.2,
                         zvalue=7, group_id=group_id)
        self._add_point(np.real(gamma_z), np.imag(gamma_z), color='crimson', size=6, zvalue=8, group_id=group_id)

        mag_l, mag_z = abs(gamma_l), abs(gamma_z)
        ang_l, ang_z = np.degrees(np.angle(gamma_l)), np.degrees(np.angle(gamma_z))
        z_in_norm = sm.z_from_gamma(gamma_z)
        self._res_lossy = (z_m, alpha_np_m, beta_rad_m, mag_l, ang_l, mag_z, ang_z, z_in_norm)

    def plot_admittance(self):
        if self.last_z is None or self.last_gamma is None or self.last_z == 0:
            return   # z = 0 (curto): y = 1/z nao existe

        if getattr(self, '_yc_group_id', None) is not None:
            self._remove_group(self._yc_group_id)
        group_id = self._new_group('yc')
        self._yc_group_id = group_id
        self._legend(group_id, 'point', 'magenta', 'Admitância y_L (botão Yc)')
        self._legend(group_id, 'line', 'purple', 'Direção de y_L (oposta à carga z_L)')

        y_gamma = sm.gamma_admittance_point(self.last_gamma)
        self._add_point(np.real(y_gamma), np.imag(y_gamma), color='magenta', size=7, zvalue=7, group_id=group_id)

        extension_factor = 1.18
        direction = extension_factor * (y_gamma / abs(y_gamma))
        self._add_curve([0, np.real(direction)], [0, np.imag(direction)], color='purple', width=1.2,
                         zvalue=6, group_id=group_id)

    def advance(self):
        """Traca a reta do centro ate o ponto Gamma (continua) mais uma
        extensao tracejada ate o anel lambda, e calcula |Gamma|/angulo."""
        gamma = self.last_gamma
        if gamma is None:
            return

        angle = np.angle(gamma)
        x_gamma, y_gamma = np.real(gamma), np.imag(gamma)
        x_end = self.r_lambda * np.cos(angle)
        y_end = self.r_lambda * np.sin(angle)

        if getattr(self, '_gamma_group_id', None) is not None:
            self._remove_group(self._gamma_group_id)
        group_id = self._new_group('gamma')
        self._gamma_group_id = group_id
        self._legend(group_id, 'line', 'blue', 'Vetor Γ (do centro até a carga)')
        self._legend(group_id, 'dashed', 'blue', 'Prolongamento de Γ até a escala de λ')

        self._add_curve([0, x_gamma], [0, y_gamma], color='blue', width=1.2, zvalue=6, group_id=group_id)
        self._add_curve([x_gamma, x_end], [y_gamma, y_end], color='blue', width=1.2, dashed=True,
                         zvalue=6, group_id=group_id)

        dist = abs(gamma)
        ang_deg = np.degrees(np.arctan2(y_gamma, x_gamma))
        ang_deg = ((ang_deg + 180) % 360) - 180

        self._res_gamma = (dist, ang_deg)

    # ------------------------------------------------------------------
    # Toco simples (serie/paralelo x curto/aberto)
    # ------------------------------------------------------------------

    def _plot_single_stub(self, is_parallel, ref_point, ref_angle_deg):
        if self.last_gamma is None:
            return

        if getattr(self, '_toco_group_id', None) is not None:
            self._remove_group(self._toco_group_id)
        group_id = self._new_group('toco_parallel' if is_parallel else 'toco_series')
        self._toco_group_id = group_id

        # circulo r=1 (ou g=1, mesma forma na carta) usado como referencia do casamento
        r_norm = 1.0
        center = r_norm / (r_norm + 1.0)
        radius = 1.0 / (r_norm + 1.0)
        theta = np.linspace(0, 2 * np.pi, 800)
        self._add_curve(center + radius * np.cos(theta), radius * np.sin(theta), color='orange',
                         width=1.2, dashed=True, zvalue=6, group_id=group_id)
        self._legend(group_id, 'dashed', 'orange',
                     'Círculo g = 1 (toco em paralelo)' if is_parallel else 'Círculo r = 1 (toco em série)')

        r_swr = abs(self.last_gamma)
        d = center
        r_imp = radius

        if r_swr > (r_imp + d) or r_swr < abs(r_imp - d) or r_swr <= 0:
            return

        points = sm.circle_intersections(0.0 + 0.0j, r_swr, complex(d, 0.0), r_imp)
        if not points:
            return

        for idx, g in enumerate(points):
            label = "A" if idx == 0 else "B"
            self._add_point(np.real(g), np.imag(g), color='orange', size=7, zvalue=7, group_id=group_id)
            self._add_curve([0.0, np.real(g)], [0.0, np.imag(g)], color='orange', width=1.0,
                             dashed=True, zvalue=6, group_id=group_id)
            self._add_text(np.real(g) + 0.02, np.imag(g) + 0.02, label, color='orange', font_size=8,
                            ha='left', va='bottom', zvalue=7, group_id=group_id)

        ang_origin_gamma = sm.gamma_admittance_point(self.last_gamma) if is_parallel else self.last_gamma
        ang_origin = (np.degrees(np.angle(ang_origin_gamma)) + 360.0) % 360.0

        solutions = []
        for gamma_pt in points:
            if is_parallel:
                w_pt = sm.z_from_gamma(gamma_pt)  # admitancia no ponto (mesma formula (1+g)/(1-g))
                stub_val = -np.imag(w_pt)
                gamma_stub = sm.gamma_of_susceptance(stub_val)
            else:
                w_pt = sm.z_from_gamma(gamma_pt)  # impedancia no ponto
                stub_val = -np.imag(w_pt)
                gamma_stub = sm.gamma_of_reactance(stub_val)

            ang_pt = (np.degrees(np.angle(gamma_pt)) + 360.0) % 360.0
            D = sm.clockwise_angle_diff(ang_origin, ang_pt) / 720.0

            ang_stub = (np.degrees(np.angle(gamma_stub)) + 360.0) % 360.0
            L = sm.clockwise_angle_diff(ref_angle_deg, ang_stub) / 720.0

            solutions.append((D, L, stub_val, gamma_stub))

        for *_, gamma_stub in solutions:
            self._add_point(np.real(gamma_stub), np.imag(gamma_stub), color='cyan', size=8,
                             symbol='x', zvalue=7, group_id=group_id)
            self._add_curve([0.0, np.real(gamma_stub)], [0.0, np.imag(gamma_stub)], color='cyan',
                             width=1.0, dashed=True, zvalue=6, group_id=group_id)

        self._add_point(ref_point[0], ref_point[1], color='orange', size=8, symbol='x', zvalue=7,
                         group_id=group_id)

        is_short = (ref_angle_deg == 0.0) == is_parallel
        self._legend(group_id, 'point', 'orange', 'Pontos de inserção do toco (A e B)')
        self._legend(group_id, 'x', 'cyan',
                     'Susceptância do toco' if is_parallel else 'Reatância do toco')
        self._legend(group_id, 'x', 'orange',
                     'Início do toco: ' + ('curto-circuito' if is_short else 'circuito aberto'))

        self._res_toco = [(D, L, stub_val) for D, L, stub_val, _ in solutions]
        self._res_toco_is_parallel = is_parallel

    def plot_toco_parallel_short(self):
        self._plot_single_stub(True, ref_point=(1.0, 0.0), ref_angle_deg=0.0)

    def plot_toco_parallel_open(self):
        self._plot_single_stub(True, ref_point=(-1.0, 0.0), ref_angle_deg=180.0)

    def plot_toco_series_short(self):
        self._plot_single_stub(False, ref_point=(-1.0, 0.0), ref_angle_deg=180.0)

    def plot_toco_series_open(self):
        self._plot_single_stub(False, ref_point=(1.0, 0.0), ref_angle_deg=0.0)

    # ------------------------------------------------------------------
    # Toco duplo — assistente de 4 passos
    # ------------------------------------------------------------------

    def _ds_direction_arrows(self, cx, cy, r, color, clockwise, count=4):
        sign = -1.0 if clockwise else 1.0
        for arrow_t in np.linspace(0, 2 * np.pi, count, endpoint=False) + (np.pi / 4):
            ax_ = cx + r * np.cos(arrow_t)
            ay_ = cy + r * np.sin(arrow_t)
            tangent = sign * np.array([-np.sin(arrow_t), np.cos(arrow_t)])
            tangent = tangent / np.linalg.norm(tangent)
            angle_deg = direction_to_arrow_angle_deg(tangent[0], tangent[1])
            arrow = make_arrow((ax_, ay_), angle_deg, color=color, head_len=8, head_width=6)
            self._add_item(arrow, group_id=self._ds_group_id)

    def _clear_double_stub(self):
        if getattr(self, '_ds_group_id', None) is not None:
            self._remove_group(self._ds_group_id)
            self._ds_group_id = None
        self._ds_intersect_gamma = []
        self._ds_prime_gamma = []
        self._ds_step_text = None

    def plot_double_stub_step(self, step, yL_norm, d1_lambda, d2_lambda):
        self._clear_double_stub()
        if step < 1:
            return
        self._ds_group_id = self._new_group('double_stub')

        # Y_L informada e a admitancia da carga propriamente dita; d1 desloca
        # essa referencia ao longo da linha ate o plano do toco 1 (rotacao no
        # sentido horario/gerador, mesmo raio = mesmo circulo de SWR).
        gamma_load = sm.gamma_from_z(yL_norm)
        gamma_at_stub1 = sm.rotate_gamma_towards_generator(gamma_load, d1_lambda)
        yL_at_stub1 = sm.z_from_gamma(gamma_at_stub1)

        self._ds_step1(yL_at_stub1, d1_lambda, d2_lambda, gamma_load)
        if step >= 2:
            self._ds_step2(yL_at_stub1, d2_lambda)
        if step >= 3:
            self._ds_step3(d2_lambda)
        if step >= 4:
            self._ds_step4(yL_at_stub1)

    def _ds_step1(self, yL_norm, d1_lambda, d_lambda, gamma_load=None):
        theta = d_lambda * 4.0 * np.pi
        t = np.linspace(0, 2 * np.pi, 800)
        gid = self._ds_group_id

        stub2_color = 'red'
        stub1_color = 'darkcyan'

        self._add_curve(0.5 + 0.5 * np.cos(t), 0.5 * np.sin(t), color=stub2_color, width=1.8, zvalue=6, group_id=gid)

        cx1 = 0.5 * np.cos(theta)
        cy1 = 0.5 * np.sin(theta)
        self._add_curve(cx1 + 0.5 * np.cos(t), cy1 + 0.5 * np.sin(t), color=stub1_color, width=1.8, zvalue=6, group_id=gid)

        self._legend(gid, 'line', stub2_color, 'Círculo g = 1 (plano do toco 2)')
        self._legend(gid, 'line', stub1_color, 'Círculo g = 1 rotacionado de d₂ (plano do toco 1)')

        r_f, cx_f, g_boundary = sm.double_stub_forbidden_region(theta)
        if r_f > 1e-6:
            hatch = make_hatched_circle((cx_f, 0.0), r_f, color='red')
            self._add_item(hatch, group_id=gid)
            self._legend(gid, 'hatch', 'red', 'Região proibida (sem solução para este d₂)')

        gamma_yL = sm.gamma_from_z(yL_norm)

        # Se d1 != 0, deixa nitido que Yl foi rotacionado sobre o circulo de
        # SWR constante: desenha o circulo (raio |Gamma_L|, mesmo antes e
        # depois da rotacao), marca a posicao original da carga e um arco com
        # seta no sentido horario (rumo ao gerador) ate a posicao atual.
        if d1_lambda != 0 and gamma_load is not None:
            r_swr = abs(gamma_load)
            swr_color = 'deeppink'
            self._add_curve(r_swr * np.cos(t), r_swr * np.sin(t), color=swr_color, width=1.0,
                             dashed=True, zvalue=4, group_id=gid)

            ang_start = np.angle(gamma_load)
            total_rot = d1_lambda * 4.0 * np.pi
            arc_t = ang_start - np.linspace(0, total_rot, max(int(total_rot / (2 * np.pi) * 400) + 40, 40))
            self._add_curve(r_swr * np.cos(arc_t), r_swr * np.sin(arc_t), color=swr_color, width=2.4,
                             zvalue=6, group_id=gid)

            ang_end = arc_t[-1]
            tangent = np.array([np.sin(ang_end), -np.cos(ang_end)])  # sentido horario
            arrow_angle = direction_to_arrow_angle_deg(tangent[0], tangent[1])
            arrow = make_arrow((r_swr * np.cos(ang_end), r_swr * np.sin(ang_end)), arrow_angle,
                                color=swr_color, head_len=12, head_width=9)
            self._add_item(arrow, group_id=gid)

            self._add_point(np.real(gamma_load), np.imag(gamma_load), color=swr_color, size=6,
                             symbol='x', zvalue=7, group_id=gid)
            self._add_text(np.real(gamma_load) + 0.04, np.imag(gamma_load) + 0.04, "Yₗ (carga)",
                            color=swr_color, bg='yellow', font_size=7, ha='left', va='bottom',
                            zvalue=8, group_id=gid)
            self._add_text(np.real(gamma_yL) + 0.04, np.imag(gamma_yL) + 0.04, "Yₗ (toco 1)",
                            color='magenta', bg='yellow', font_size=7, ha='left', va='bottom',
                            zvalue=8, group_id=gid)
            self._legend(gid, 'x', swr_color, 'Admitância da carga y_L (posição original)')
            self._legend(gid, 'line', swr_color, 'Deslocamento d₁ da carga até o toco 1')
            self._legend(gid, 'dashed', swr_color, 'Círculo de SWR da carga')

        self._add_point(np.real(gamma_yL), np.imag(gamma_yL), color='magenta', size=7, zvalue=7, group_id=gid)
        self._legend(gid, 'point', 'magenta', 'Admitância y_L no plano do toco 1')

        g = np.real(yL_norm)
        b = np.imag(yL_norm)
        rot_deg = np.degrees(theta)

        forbidden_note = ""
        if g_boundary is not None:
            forbidden_note = f"<br>Região proibida (hachurada): g &gt; {g_boundary:.4f}"
            if g > g_boundary:
                forbidden_note += "<br>⚠ Yₗ está na região proibida — sem solução de toco duplo para este d₂!"

        yl_label = "Yₗ (no plano do toco 1)" if d1_lambda != 0 else "Yₗ"
        self._ds_step_text = (
            f"[Passo 1]<br>"
            f"{yl_label} = {g:.4f} {'+' if b >= 0 else '-'} j{abs(b):.4f}<br>"
            f"d₁ = {d1_lambda:.4f}λ  (carga → toco 1)<br>"
            f"d₂ = {d_lambda:.4f}λ  (rotação = {rot_deg:.2f}°)<br>"
            f"<span style='color:{stub2_color};'>Círculo de condutância unitária g = 1 (toco 2, fixo)</span><br>"
            f"<span style='color:{stub1_color};'>Círculo g = 1 rotacionado {rot_deg:.1f}° anti-horário (toco 1)</span>"
            f"{forbidden_note}"
        )

    def _ds_step2(self, yL_norm, d_lambda):
        theta = d_lambda * 4.0 * np.pi
        gL = np.real(yL_norm)
        gid = self._ds_group_id

        if gL <= -1:
            return
        cg_cx = gL / (gL + 1.0)
        cg_r = 1.0 / abs(gL + 1.0)

        t = np.linspace(0, 2 * np.pi, 800)
        self._add_curve(cg_cx + cg_r * np.cos(t), cg_r * np.sin(t), color='blue', width=1.8,
                         dashed=True, zvalue=6, group_id=gid)
        self._ds_direction_arrows(cg_cx, 0.0, cg_r, 'blue', clockwise=False)
        self._legend(gid, 'dashed', 'blue', 'Círculo de condutância g = g_L (passo 2)')

        s1_cx = 0.5 * np.cos(theta)
        s1_cy = 0.5 * np.sin(theta)
        s1_r = 0.5

        points = sm.circle_intersections(complex(cg_cx, 0.0), cg_r, complex(s1_cx, s1_cy), s1_r)
        if not points:
            self._ds_step_text = (
                f"[Passo 2]<br>"
                f"Sem solução: g = {gL:.4f} não intercepta o círculo do toco 1.<br>"
                f"Ajuste d₁, d₂ ou a carga."
            )
            return

        pts_gamma = points
        self._ds_intersect_gamma = pts_gamma
        self._legend(gid, 'point', 'blue', 'Pontos P1 e P2 (com o toco 1)')

        y_pts = [sm.z_from_gamma(g) for g in pts_gamma]
        labels_txt = ('P1', 'P2')
        for i, gamma_pt in enumerate(pts_gamma):
            self._add_point(np.real(gamma_pt), np.imag(gamma_pt), color='blue', size=7, zvalue=8, group_id=gid)
            self._add_text(np.real(gamma_pt) + 0.04, np.imag(gamma_pt) + 0.04, labels_txt[i], color='blue',
                            bg='yellow', font_size=8, ha='left', va='bottom', zvalue=9, group_id=gid)

        b1 = np.imag(y_pts[0])
        b2 = np.imag(y_pts[1])
        bs1_A = b1 - np.imag(yL_norm)
        bs1_B = b2 - np.imag(yL_norm)

        self._ds_step_text = (
            f"[Passo 2]<br>"
            f"<span style='color:blue;'>Círculo g={gL:.4f}</span> (condutância constante de yₗ, "
            f"percorrido no sentido anti-horário)<br>"
            f"Cálculo: Yₛ₁ = P1 - Yₗ  ou  Yₛ₁ = P2 - Yₗ<br>"
            f"P1 = {_fmt_complex(y_pts[0])}  →  Yₛ₁ = {_fmt_j(bs1_A)}<br>"
            f"P2 = {_fmt_complex(y_pts[1])}  →  Yₛ₁ = {_fmt_j(bs1_B)}"
        )

    def _ds_step3(self, d_lambda):
        pts_gamma = getattr(self, '_ds_intersect_gamma', [])
        if not pts_gamma:
            return

        theta = d_lambda * 4.0 * np.pi
        t = np.linspace(0, 2 * np.pi, 800)
        gid = self._ds_group_id

        swr_colors = ('darkorange', 'darkviolet')
        prime_lbl = ("P1'", "P2'")

        y_primes = []
        prime_gammas = []

        for i, gamma_p in enumerate(pts_gamma):
            r = abs(gamma_p)
            self._add_curve(r * np.cos(t), r * np.sin(t), color=swr_colors[i], width=2.0,
                             dashed=True, zvalue=5, group_id=gid)
            self._ds_direction_arrows(0.0, 0.0, r, swr_colors[i], clockwise=True)

            gamma_prime = gamma_p * np.exp(-1j * theta)
            prime_gammas.append(gamma_prime)
            y_prime = sm.z_from_gamma(gamma_prime)
            y_primes.append(y_prime)

            self._add_point(np.real(gamma_prime), np.imag(gamma_prime), color='limegreen', size=7,
                             zvalue=8, group_id=gid)
            self._add_text(np.real(gamma_prime) + 0.04, np.imag(gamma_prime) + 0.04, prime_lbl[i],
                            color='limegreen', bg='yellow', font_size=8, ha='left', va='bottom',
                            zvalue=9, group_id=gid)

        self._ds_prime_gamma = prime_gammas
        self._legend(gid, 'dashed', swr_colors[0], 'Círculo de SWR de P1 (solução A)')
        if len(pts_gamma) > 1:
            self._legend(gid, 'dashed', swr_colors[1], 'Círculo de SWR de P2 (solução B)')
        self._legend(gid, 'point', 'limegreen', "Pontos P1' e P2' (no plano do toco 2)")

        lines = ["[Passo 3]", "Cálculo: Yₛ₂ = O - P1'  ou  Yₛ₂ = O - P2'  (O = 1+j0)"]
        for i, yp in enumerate(y_primes):
            bs2 = np.imag(1.0 - yp)
            lines.append(
                f"<span style='color:{swr_colors[i]};'>{prime_lbl[i]}</span>"
                f" = {_fmt_complex(yp)}  →  Yₛ₂ = {_fmt_j(bs2)}"
            )

        self._ds_step_text = "<br>".join(lines)

    def _ds_step4(self, yL_norm):
        pts_gamma = getattr(self, '_ds_intersect_gamma', [])
        prime_gamma = getattr(self, '_ds_prime_gamma', [])
        if not pts_gamma or not prime_gamma:
            return
        gid = self._ds_group_id

        y_pts = [sm.z_from_gamma(g) for g in pts_gamma]
        y_primes = [sm.z_from_gamma(g) for g in prime_gamma]

        bs1 = [np.imag(yp) - np.imag(yL_norm) for yp in y_pts]
        bs2 = [-np.imag(yp) for yp in y_primes]

        colors = {'Yₛ₁(A)': 'red', 'Yₛ₁(B)': 'royalblue', 'Yₛ₂(A)': 'hotpink', 'Yₛ₂(B)': 'teal'}
        points_data = [(bs1[0], 'Yₛ₁(A)'), (bs1[1], 'Yₛ₁(B)'), (bs2[0], 'Yₛ₂(A)'), (bs2[1], 'Yₛ₂(B)')]

        for b_val, lbl in points_data:
            col = colors[lbl]
            gam = sm.gamma_of_susceptance(b_val)
            rx, ry = np.real(gam), np.imag(gam)
            self._add_curve([0.0, rx], [0.0, ry], color=col, width=1.5, zvalue=6, group_id=gid)
            self._add_point(rx, ry, color=col, size=7, zvalue=8, group_id=gid)
            self._add_text(rx + 0.04, ry + 0.04, lbl, color=col, bg='yellow', font_size=8,
                            ha='left', va='bottom', zvalue=9, group_id=gid)
            toco = 'Toco 1' if lbl.startswith('Yₛ₁') else 'Toco 2'
            self._legend(gid, 'line', col, f'{toco}, solução {lbl[-2]} ({lbl}): susceptância e comprimento')

        ls1_A = sm.short_stub_length_from_susceptance(bs1[0])
        ls1_B = sm.short_stub_length_from_susceptance(bs1[1])
        ls2_A = sm.short_stub_length_from_susceptance(bs2[0])
        ls2_B = sm.short_stub_length_from_susceptance(bs2[1])

        self._ds_step_text = (
            "[Passo 4]<br>"
            f"Solução A: Toco 1 = {ls1_A:.4f}λ (b = {bs1[0]:+.4f})   "
            f"Toco 2 = {ls2_A:.4f}λ (b = {bs2[0]:+.4f})<br>"
            f"Solução B: Toco 1 = {ls1_B:.4f}λ (b = {bs1[1]:+.4f})   "
            f"Toco 2 = {ls2_B:.4f}λ (b = {bs2[1]:+.4f})"
        )
