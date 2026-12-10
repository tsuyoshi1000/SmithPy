import matplotlib
matplotlib.use("QtAgg")

import os
import sys
import time
import numpy as np

from PySide6.QtCore import Qt, QTimer, QPointF
from PySide6.QtGui import QPixmap, QIcon
from PySide6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QLineEdit, QPushButton, QComboBox, QFrame, QSlider, QFileDialog,
    QGroupBox, QScrollArea, QMessageBox, QDialog, QListWidget
)
from PySide6.QtPdf import QPdfDocument
from PySide6.QtPdfWidgets import QPdfView

from matplotlib.backends.backend_qtagg import (
    FigureCanvasQTAgg as FigureCanvas,
    NavigationToolbar2QT as NavigationToolbarBase
)
from matplotlib import cbook
from matplotlib.backends.qt_compat import QtGui as _MplQtGui

from matplotlib.figure import Figure
from matplotlib.animation import FuncAnimation
from matplotlib.patches import Circle


def _base_dir():
    """Retorna o diretório base do projeto, compatível com PyInstaller --onefile."""
    if getattr(sys, 'frozen', False):
        return sys._MEIPASS
    return os.path.dirname(os.path.abspath(__file__))


def load_app_icon():
    """Carrega o ícone do programa (janela, barra de tarefas)."""
    base_dir = getattr(sys, "_MEIPASS", _base_dir())
    file_candidates = [
        os.path.join(base_dir, "images", "app_icon.png"),
        os.path.join(base_dir, "images", "app_icon.ico"),
        os.path.join(_base_dir(), "images", "app_icon.png"),
        os.path.join(_base_dir(), "images", "app_icon.ico"),
    ]
    for path in file_candidates:
        if os.path.exists(path):
            icon = QIcon(path)
            if not icon.isNull():
                return icon
    return None


class NavigationToolbar(NavigationToolbarBase):

    toolitems = (
        ('Pan', 'Mover a carta de Smith (clique e arraste)', 'move', 'pan'),
        ('Save', 'Salvar a carta de Smith como imagem', 'filesave', 'save_figure'),
    )

    def set_message(self, s):
        # Suprime o label de coordenadas da toolbar (já exibido no painel de
        # Impedância) — esse label redimensiona a toolbar a cada movimento
        # do mouse, fazendo os botões "pularem" de tamanho.
        pass

    def _icon(self, name):
        # Versão sem inversão de cor: o matplotlib troca o ícone para branco
        # quando detecta paleta escura (modo escuro do Windows), o que o
        # deixa invisível sobre o fundo claro usado nesta toolbar.
        path_regular = cbook._get_data_path('images', name)
        path_large = path_regular.with_name(
            path_regular.name.replace('.png', '_large.png'))
        filename = str(path_large if path_large.exists() else path_regular)
        pm = _MplQtGui.QPixmap(filename)
        pm.setDevicePixelRatio(self.devicePixelRatioF() or 1)
        return _MplQtGui.QIcon(pm)

    def save_figure(self, *args):
        file_filter = (
            "PNG (*.png);;JPEG (*.jpg *.jpeg);;TIFF (*.tif *.tiff);;"
            "BMP (*.bmp);;PDF (*.pdf);;SVG (*.svg)"
        )
        default_name = "smith_chart.png"

        file_name, _ = QFileDialog.getSaveFileName(
            self,
            "Salvar imagem da Carta de Smith",
            default_name,
            file_filter,
        )
        if not file_name:
            return

        ext = os.path.splitext(file_name)[1].lower()
        raster_exts = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp"}

        fig = self.canvas.figure
        orig_visible = fig.patch.get_visible()
        orig_fc = fig.get_facecolor()
        orig_ec = fig.get_edgecolor()
        orig_ax_fc = [ax.get_facecolor() for ax in fig.axes]

        try:
            # Forca fundo branco para manter fidelidade de cores na exportacao.
            fig.patch.set_visible(True)
            fig.set_facecolor("white")
            fig.set_edgecolor("white")
            for ax in fig.axes:
                ax.set_facecolor("white")

            save_kwargs = {
                "facecolor": "white",
                "edgecolor": "white",
                "transparent": False,
                "bbox_inches": "tight",
                "pad_inches": 0.03,
            }

            if ext in raster_exts:
                save_kwargs["dpi"] = 450

            fig.savefig(file_name, **save_kwargs)
        finally:
            fig.patch.set_visible(orig_visible)
            fig.set_facecolor(orig_fc)
            fig.set_edgecolor(orig_ec)
            for ax, fc in zip(fig.axes, orig_ax_fc):
                ax.set_facecolor(fc)



class SmithChartCanvas(FigureCanvas):

    def __init__(self):
        self.fig = Figure()
        self.fig.canvas.mpl_connect('motion_notify_event', self.show_normalized_coordinates)
        # ---- ajustar bordas da figura ----
        self.fig.subplots_adjust(
            left=0.0,
            right=1,
            bottom=0.0,
            top=1
        )

        super().__init__(self.fig)

        self.ax = self.fig.add_subplot(111)
        self.zoom_factor = 1.0
        self.base_xlim = None
        self.base_ylim = None
        
        self.ax.format_coord = self.format_smith_coordinates

        self.fig.canvas.mpl_connect('draw_event', self.on_draw)
        self.fig.canvas.mpl_connect('button_press_event', self.on_chart_click)
        self.fig.canvas.mpl_connect('button_press_event', self.on_angle_press)
        self.fig.canvas.mpl_connect('motion_notify_event', self.on_angle_motion)
        self.fig.canvas.mpl_connect('button_release_event', self.on_angle_release)

        # Blitting background cache
        self._blit_bg = None

        self.draw_chart()
        # estado do botão 'Avançar' (0=pronto, 1=linha desenhada, 2=texto mostrado)
        self.advance_state = 0
        self.adv_line = None
        self.gamma_text = None
        self.swr_text = None
        self.lambda_text = None
        self.vm_text = None
        self.zc_text = None
        self.coord_callback = None
        self.yc_text = None
        self.yc_point = None
        self.yc_line = None
        self.z_ent_point = None
        self.z_ent_line = None
        self.last_gamma = None
        self.last_z = None
        self.toco_circle = None
        self.toco_points = []
        self.toco_labels = []
        self.toco_text = None
        self.toco_ys_points = []
        self.toco_ys_lines = []
        self.toco_pcc_point = None
        self.toco_image = None
        self.toco_ab_lines = []
        self.vertical_tool_enabled = False
        self.vertical_lines = []
        self.erase_mode_enabled = False
        self.deletable_line_gid = 'user_line'
        self.delete_group_counter = 0

        # Ferramenta de ângulo entre duas retas
        self.angle_tool_enabled = False
        self.angle_lines = [None, None]
        self.angle_line_labels = [None, None]
        self.angle_deg = [45.0, -45.0]
        self.angle_colors = ('indigo', 'red')
        self.angle_names = ('Referência', 'Alvo')
        self.angle_direction = 'gerador'  # 'gerador' (horário) ou 'carga' (anti-horário)
        self._angle_line_ext = 1.3
        self._angle_drag_idx = None
        self._angle_pick_tol_deg = 6.0
        self.angle_result_callback = None
        self.gamma_line = None
        self.gamma_line_ext = None
        self.lossy_gamma_line = None
        self.lossy_gamma_point = None
        self.lossy_gamma_text = None
        self._last_text_size = None
        self._last_coord_label = None
        self._last_coord_update_ts = 0.0
        self._coord_update_interval_s = 1.0 / 40.0

        # double stub attributes
        self.ds_stub1_circle = None
        self.ds_stub2_circle = None
        self.ds_forbidden_region = None
        self.ds_yL_point = None
        self.ds_gL_circle = None
        self.ds_gL_arrows = []
        self.ds_p1_point = None
        self.ds_p2_point = None
        self.ds_p_labels = []
        self.ds_swr1_circle = None
        self.ds_swr2_circle = None
        self.ds_swr_arrows = []
        self.ds_p1_prime = None
        self.ds_p2_prime = None
        self.ds_p_prime_labels = []
        self._ds_intersect_gamma = []
        self._ds_prime_gamma = []
        self.ds_stub_points = []
        self.ds_stub_lines = []
        self.ds_stub_text_labels = []
        self.ds_texts = []
        self.ds_step1_image = None

        self._text_rescale_timer = QTimer(self)
        self._text_rescale_timer.setSingleShot(True)
        self._text_rescale_timer.timeout.connect(self._update_scaled_texts)
        self.ax.callbacks.connect('xlim_changed', self.on_limits_change)
        self.ax.callbacks.connect('ylim_changed', self.on_limits_change)




    def _capture_base_limits(self):
        self.base_xlim = tuple(self.ax.get_xlim())
        self.base_ylim = tuple(self.ax.get_ylim())


    def _apply_zoom(self):
        if self.base_xlim is None or self.base_ylim is None:
            return

        x0, x1 = self.base_xlim
        y0, y1 = self.base_ylim

        # Sem zoom: mantém a visão original completa (inclui as escalas
        # auxiliares abaixo da carta).
        if self.zoom_factor <= 1.0 + 1e-9:
            self.ax.set_xlim(x0, x1)
            self.ax.set_ylim(y0, y1)
            return

        # Com zoom: centraliza sempre no centro geométrico real da carta de
        # Smith (0, 0), e não no ponto médio da área visível (que inclui as
        # escalas abaixo da carta e ficaria deslocado para baixo).
        half_w = (x1 - x0) / (2.0 * self.zoom_factor)
        half_h = (y1 - y0) / (2.0 * self.zoom_factor)

        self.ax.set_xlim(-half_w, half_w)
        self.ax.set_ylim(-half_h, half_h)


    def set_zoom_factor(self, zoom_factor):
        try:
            z = float(zoom_factor)
        except Exception:
            return

        z = max(1.0, min(z, 10.0))
        if abs(z - self.zoom_factor) < 1e-12:
            return

        self.zoom_factor = z
        self._apply_zoom()
        self.draw_idle()
    

    def on_draw(self, event):
        self._schedule_text_rescale()
        try:
            self._blit_bg = self.fig.canvas.copy_from_bbox(self.fig.bbox)
        except Exception:
            self._blit_bg = None


    def _get_scaled_text_size(self):
        xlim = self.ax.get_xlim()
        current_range = max(abs(xlim[1] - xlim[0]), 1e-9)
        scale = 2.0 / current_range
        base_size = 6.0
        new_size = base_size * scale
        return max(4.0, min(new_size, 25.0))


    def _schedule_text_rescale(self):
        if not self._text_rescale_timer.isActive():
            self._text_rescale_timer.start(24)


    def _update_scaled_texts(self):
        new_size = self._get_scaled_text_size()

        has_changes = False
        for text in self.ax.texts:
            try:
                if text.get_gid() == 'fixed_overlay':
                    continue
            except Exception:
                pass

            try:
                if abs(float(text.get_fontsize()) - new_size) >= 0.05:
                    text.set_fontsize(new_size)
                    has_changes = True
            except Exception:
                text.set_fontsize(new_size)
                has_changes = True

        self._last_text_size = new_size
        if has_changes:
            self.draw_idle()


    def _clear_coord_overlay(self):
        if self._last_coord_label is None:
            return
        self._last_coord_label = None
        if self.coord_callback is not None:
            try:
                self.coord_callback("z = —")
            except Exception:
                pass


    def on_limits_change(self, ax):
        self._schedule_text_rescale()


    def set_vertical_tool_enabled(self, enabled):
        self.vertical_tool_enabled = bool(enabled)
        if self.vertical_tool_enabled:
            if self.last_gamma is not None:
                # Reusa o fluxo do SWR para manter circulo e retas sincronizados.
                self.plot_swr(self.last_gamma)
        else:
            self.clear_vertical_guides()
            self.draw_idle()


    def set_erase_mode_enabled(self, enabled):
        self.erase_mode_enabled = bool(enabled)


    # ── Ferramenta de ângulo entre duas retas ─────────────────────

    def set_angle_tool_enabled(self, enabled):
        self.angle_tool_enabled = bool(enabled)
        if self.angle_tool_enabled:
            self._create_angle_lines()
        else:
            self._remove_angle_lines()
        self.draw_idle()


    def _create_angle_lines(self):
        self._remove_angle_lines(notify=False)
        for i in range(2):
            ang = np.radians(self.angle_deg[i])
            x = self._angle_line_ext * np.cos(ang)
            y = self._angle_line_ext * np.sin(ang)
            ln, = self.ax.plot(
                [0.0, x], [0.0, y],
                color=self.angle_colors[i], linestyle='-.', linewidth=1.8,
                zorder=9, clip_on=False,
            )
            self.angle_lines[i] = ln
            lbl = self.ax.text(
                x, y, f" {self.angle_names[i]}",
                color=self.angle_colors[i], fontsize=8, fontweight='bold',
                ha=('left' if x >= 0 else 'right'),
                va=('bottom' if y >= 0 else 'top'),
                zorder=10, clip_on=False,
            )
            self.angle_line_labels[i] = lbl
        self._update_angle_result()


    def _remove_angle_lines(self, notify=True):
        for i in range(2):
            ln = self.angle_lines[i]
            if ln is not None:
                try:
                    ln.remove()
                except Exception:
                    pass
                self.angle_lines[i] = None
            lbl = self.angle_line_labels[i]
            if lbl is not None:
                try:
                    lbl.remove()
                except Exception:
                    pass
                self.angle_line_labels[i] = None
        if notify and self.angle_result_callback is not None:
            try:
                self.angle_result_callback("—", "—")
            except Exception:
                pass


    def _redraw_angle_line(self, idx):
        ln = self.angle_lines[idx]
        if ln is None:
            return
        ang = np.radians(self.angle_deg[idx])
        x = self._angle_line_ext * np.cos(ang)
        y = self._angle_line_ext * np.sin(ang)
        ln.set_data([0.0, x], [0.0, y])
        lbl = self.angle_line_labels[idx]
        if lbl is not None:
            lbl.set_position((x, y))
            lbl.set_ha('left' if x >= 0 else 'right')
            lbl.set_va('bottom' if y >= 0 else 'top')


    def set_angle_direction(self, direction):
        self.angle_direction = direction
        self._update_angle_result()


    def _update_angle_result(self):
        a_ref = self.angle_deg[0]   # Referência
        a_alvo = self.angle_deg[1]  # Alvo

        if self.angle_direction == 'gerador':
            # Sentido do gerador: exclusivamente horário, da Referência para o Alvo.
            diff = (a_ref - a_alvo) % 360.0
        else:
            # Sentido da carga: exclusivamente anti-horário, da Referência para o Alvo.
            diff = (a_alvo - a_ref) % 360.0

        length_lambda = diff / 720.0
        if self.angle_result_callback is not None:
            try:
                self.angle_result_callback(f"{diff:.2f}°", f"{length_lambda:.6f}λ")
            except Exception:
                pass


    def on_angle_press(self, event):
        if not self.angle_tool_enabled:
            return
        if event.inaxes != self.ax or event.xdata is None or event.ydata is None:
            return
        btn = getattr(event, 'button', None)
        is_left = (btn == 1) or (getattr(btn, 'name', '').lower() == 'left')
        if not is_left:
            return

        mouse_r = np.hypot(event.xdata, event.ydata)
        if mouse_r < 0.05:
            return
        mouse_ang = np.degrees(np.arctan2(event.ydata, event.xdata))

        best_idx = None
        best_diff = 1e9
        for i, ang in enumerate(self.angle_deg):
            diff = abs((mouse_ang - ang + 180.0) % 360.0 - 180.0)
            if diff < best_diff:
                best_diff = diff
                best_idx = i
        if best_diff <= self._angle_pick_tol_deg:
            self._angle_drag_idx = best_idx


    def on_angle_motion(self, event):
        if self._angle_drag_idx is None:
            return
        if not self.angle_tool_enabled:
            self._angle_drag_idx = None
            return
        if event.inaxes != self.ax or event.xdata is None or event.ydata is None:
            return

        new_ang = np.degrees(np.arctan2(event.ydata, event.xdata))
        self.angle_deg[self._angle_drag_idx] = new_ang
        self._redraw_angle_line(self._angle_drag_idx)
        self._update_angle_result()
        self.draw_idle()


    def on_angle_release(self, event):
        self._angle_drag_idx = None


    def _new_delete_group_id(self, prefix='plot'):
        self.delete_group_counter += 1
        return f"{prefix}_{self.delete_group_counter}"


    def _mark_deletable_line(self, line, group_id=None):
        if line is None:
            return group_id
        if group_id is None:
            group_id = self._new_delete_group_id()
        try:
            line.set_gid(self.deletable_line_gid)
            line.set_pickradius(6)
            setattr(line, '_delete_group_id', group_id)
        except Exception:
            pass
        return group_id


    def _line_hit_test(self, line, event, tol_px=12.0):
        # teste robusto: distancia do clique aos segmentos da linha em pixels
        if event.x is None or event.y is None:
            return False

        try:
            xdata = np.asarray(line.get_xdata(), dtype=float)
            ydata = np.asarray(line.get_ydata(), dtype=float)
        except Exception:
            return False

        if xdata.size == 0 or ydata.size == 0:
            return False

        n = min(xdata.size, ydata.size)
        pts = np.column_stack((xdata[:n], ydata[:n]))
        if n < 2:
            return False

        finite_mask = np.isfinite(pts[:, 0]) & np.isfinite(pts[:, 1])
        pts = pts[finite_mask]
        if pts.shape[0] < 2:
            return False

        try:
            pts_disp = self.ax.transData.transform(pts)
        except Exception:
            return False

        click = np.array([event.x, event.y], dtype=float)

        p0 = pts_disp[:-1]
        p1 = pts_disp[1:]
        seg = p1 - p0
        w = click - p0

        seg_len2 = np.sum(seg * seg, axis=1)
        valid = seg_len2 > 1e-12
        if not np.any(valid):
            d2 = np.sum((pts_disp - click) ** 2, axis=1)
            return bool(np.min(d2) <= (tol_px ** 2))

        p0 = p0[valid]
        seg = seg[valid]
        w = w[valid]
        seg_len2 = seg_len2[valid]

        t = np.sum(w * seg, axis=1) / seg_len2
        t = np.clip(t, 0.0, 1.0)
        proj = p0 + seg * t[:, None]
        d2 = np.sum((proj - click) ** 2, axis=1)
        if np.min(d2) <= (tol_px ** 2):
            return True

        # fallback adicional: distancia aos vertices
        d2_pts = np.sum((pts_disp - click) ** 2, axis=1)
        return bool(np.min(d2_pts) <= (tol_px ** 2))


    def _remove_line_reference(self, line):
        if getattr(self, 'lossy_gamma_line', None) is line or getattr(self, 'lossy_gamma_point', None) is line:
            if getattr(self, 'lossy_gamma_text', None) is not None:
                try:
                    self.lossy_gamma_text.remove()
                except Exception:
                    pass
                self.lossy_gamma_text = None

        single_attrs = [
            'swr_circle', 'toco_circle', 'yc_line', 'yc_point',
            'z_ent_line', 'z_ent_point', 'gamma_line', 'gamma_line_ext',
            'toco_pcc_point', 'lossy_gamma_line', 'lossy_gamma_point'
        ]
        for attr in single_attrs:
            if getattr(self, attr, None) is line:
                setattr(self, attr, None)

        list_attrs = ['vertical_lines', 'toco_ab_lines', 'toco_ys_lines', 'toco_points', 'toco_ys_points']
        for attr in list_attrs:
            items = getattr(self, attr, None)
            if isinstance(items, list):
                setattr(self, attr, [it for it in items if it is not line])


    def _remove_group_by_id(self, group_id):
        if not group_id:
            return False

        removed_any = False
        for line in list(self.ax.lines):
            try:
                if getattr(line, '_delete_group_id', None) != group_id:
                    continue
                self._remove_line_reference(line)
                line.remove()
                removed_any = True
            except Exception:
                pass
        return removed_any


    def clear_vertical_guides(self):
        for line in getattr(self, 'vertical_lines', []):
            try:
                line.remove()
            except Exception:
                pass
        self.vertical_lines = []


    def draw_vertical_guides_for_swr(self, gamma=None):
        if gamma is None:
            gamma = getattr(self, 'last_gamma', None)
        if gamma is None:
            self.clear_vertical_guides()
            return

        radius = abs(gamma)
        y_bottom = getattr(self, 'scale3_y', self.ax.get_ylim()[0])
        y_top = 0.0
        group_id = self._new_delete_group_id('vertical')

        self.clear_vertical_guides()

        left_line, = self.ax.plot(
            [-radius, -radius],
            [y_top, y_bottom],
            color='deepskyblue',
            linestyle='--',
            linewidth=1.2,
            zorder=8
        )
        self._mark_deletable_line(left_line, group_id)
        right_line, = self.ax.plot(
            [radius, radius],
            [y_top, y_bottom],
            color='deepskyblue',
            linestyle='--',
            linewidth=1.2,
            zorder=8
        )
        self._mark_deletable_line(right_line, group_id)
        self.vertical_lines = [left_line, right_line]


    def on_chart_click(self, event):
        if not getattr(self, 'erase_mode_enabled', False):
            return
        if event.inaxes != self.ax:
            return

        btn = getattr(event, 'button', None)
        is_left = (btn == 1) or (getattr(btn, 'name', '').lower() == 'left')
        if not is_left:
            return

        for line in reversed(list(self.ax.lines)):
            try:
                if line.get_gid() != self.deletable_line_gid:
                    continue
                hit, _ = line.contains(event)
                if not hit and not self._line_hit_test(line, event):
                    continue
                group_id = getattr(line, '_delete_group_id', None)
                removed = self._remove_group_by_id(group_id)
                if not removed:
                    self._remove_line_reference(line)
                    line.remove()
                self.draw_idle()
                return
            except Exception:
                pass




    def show_normalized_coordinates(self, event):

        if event.inaxes != self.ax:
            self._clear_coord_overlay()
            return

        if event.xdata is None or event.ydata is None:
            self._clear_coord_overlay()
            return

        # Durante arraste (pan/zoom), evita atualizar label a cada evento.
        if getattr(event, 'button', None) is not None:
            return

        gamma = complex(event.xdata, event.ydata)

        # fora da carta
        if abs(gamma) >= 1:
            self._clear_coord_overlay()
            return

        # Limita atualizacoes de hover para reduzir travamentos em movimento.
        now = time.perf_counter()
        if now - self._last_coord_update_ts < self._coord_update_interval_s:
            return
        self._last_coord_update_ts = now

        # conversão Γ → z normalizado
        z = (1 + gamma) / (1 - gamma)

        r = np.real(z)
        x = np.imag(z)

        s = f"z = {r:.3f} {'+' if x>=0 else '-'} j{abs(x):.3f}"
        if s == self._last_coord_label:
            return

        self._last_coord_label = s
        if self.coord_callback is not None:
            try:
                self.coord_callback(s)
            except Exception:
                pass


    def format_smith_coordinates(self, x, y):

        gamma = complex(x, y)

        if abs(gamma) >= 1:
            return ""

        z = (1 + gamma) / (1 - gamma)

        r = np.real(z)
        x_im = np.imag(z)

        return f"z = {r:.3f} {'+' if x_im >= 0 else '-'} j{abs(x_im):.3f}"



    def draw_chart(self):
        self.ax.clear()
        self.toco_image = None

        theta = np.linspace(0, 2*np.pi, 600)

        x_range = np.linspace(-50, 50, 600)
        r_range = np.linspace(0, 50, 600)


        # Círculo externo
        self.ax.plot(np.cos(theta), np.sin(theta), 'k', linewidth=1.2)
        
        # ---- ponto central (Γ = 0) ----
        self.ax.plot(0, 0,
                    marker='o',
                    color='green',
                    markersize=6,
                    zorder=5)


        # Valores mais densos (modelo clássico)
        r_values_major = [0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1, 1.2, 1.4,
        1.6, 1.8, 2, 3, 4, 5, 10, 20, 50]

        r_values_minor = [
            0.05, 0.1, 0.15, 0.25, 0.35, 0.45, 0.55, 0.65, 0.75, 0.85, 0.95,
            1.1, 1.3, 1.5, 1.7, 1.9, 2.5, 3.5, 4.5, 7, 8, 9
        ]

        # Major reatance ticks (inclui valores pequenos e os maiores solicitados)
        x_values_major = [
            0.2, 0.4, 0.6, 0.8, 1, 1.2, 1.4, 1.6, 1.8, 2,
            3, 4, 5, 10, 20, 50
        ]

        # Minor reatance ticks (mais densos perto da origem; mantemos alguns maiores também)
        x_values_minor = [
            0.05, 0.1, 0.15, 0.25, 0.3, 0.35, 0.45, 0.5, 0.55, 0.65, 0.7, 0.75, 0.85,
            0.9, 0.95, 1.1, 1.3, 1.5, 1.7, 1.9, 2.2, 2.4, 2.6, 2.8,
            3.0, 3.5, 4.0, 4.5, 5.0, 6, 7, 8, 9, 10, 12, 14, 16, 18, 20, 30, 40, 50
        ]

        x_range = np.linspace(-50, 50, 4000)
        r_range = np.linspace(0, 50, 4000)

        # Resistência constante
        for r in r_values_minor:
            z = r + 1j * x_range
            gamma = (z - 1) / (z + 1)
            self.ax.plot(np.real(gamma), np.imag(gamma),
                        color='black', linewidth=0.3)

        for r in r_values_major:
            z = r + 1j * x_range
            gamma = (z - 1) / (z + 1)
            self.ax.plot(np.real(gamma), np.imag(gamma),
                        color='black', linewidth=0.8)
            # ---- escrever valor de r no eixo real ----
            if r != 0:
                z0 = r + 0j
                gamma0 = (z0 - 1) / (z0 + 1)
                self.ax.text(np.real(gamma0),
                            0.02,
                            f"{r}",
                            fontsize=5,color='black',bbox=dict(facecolor='yellow',edgecolor='none', pad=0.1),
                            va='top',
                            ha='right')

        # Reatância positiva e negativa
        for x in x_values_minor:
            z = r_range + 1j * x
            gamma = (z - 1) / (z + 1)
            self.ax.plot(np.real(gamma), np.imag(gamma),
                        color='black', linewidth=0.3)

            z = r_range - 1j * x
            gamma = (z - 1) / (z + 1)
            self.ax.plot(np.real(gamma), np.imag(gamma),
                        color='black', linewidth=0.3)

        for x in x_values_major:
            z = r_range + 1j * x
            gamma = (z - 1) / (z + 1)
            self.ax.plot(np.real(gamma), np.imag(gamma),
                        color='black', linewidth=0.8)

            z = r_range - 1j * x
            gamma = (z - 1) / (z + 1)
            self.ax.plot(np.real(gamma), np.imag(gamma),
                        color='black', linewidth=0.8)
            
            # ---- posição externa para rótulos ----
            # posição mais externa para conseguir mostrar rótulos de reatâncias maiores
            r_label = 0.1   # aumente se desejar rótulos mais afastados

            # ---- escrever +jx e -jx ----
            # colocamos os rótulos fora da circunferência principal, mas alinhados
            # angularmente com as curvas de reatância correspondentes.
            def _label_position_for_reactance(x_val, sign=1):
                # tenta encontrar um ponto na curva (varrendo alguns r de referência)
                r_tests = [0.05, 0.1, 0.2, 0.5, 1.0, 2.0]
                for r_t in r_tests:
                    zt = r_t + 1j * (sign * x_val)
                    gt = (zt - 1) / (zt + 1)
                    if np.abs(gt) < 0.99:
                        ang = np.angle(gt)
                        mag = np.abs(gt)
                        return ang, mag
                # fallback: use r=0 (puro jx) mesmo que esteja próximo do limite
                zt = 0 + 1j * (sign * x_val)
                gt = (zt - 1) / (zt + 1)
                return np.angle(gt), np.abs(gt)

            # +jx
            ang_p, mag_p = _label_position_for_reactance(x, sign=1)
            # aproximar mais do limite da circunferência
            label_radius_p = max(0.95, mag_p + 0.02)
            pos_p = label_radius_p * np.exp(1j * ang_p)
            self.ax.text(np.real(pos_p), np.imag(pos_p), f"{x}j", bbox=dict(facecolor='yellow',edgecolor='none', pad=0.1), fontsize=6, ha='right', va='center')

            # -jx
            ang_n, mag_n = _label_position_for_reactance(x, sign=-1)
            label_radius_n = max(0.95, mag_n + 0.02)
            pos_n = label_radius_n * np.exp(1j * ang_n)
            self.ax.text(np.real(pos_n), np.imag(pos_n), f"-{x}j", bbox=dict(facecolor='yellow', edgecolor='none', pad=0.1) ,fontsize=6, ha='right', va='center')


        # Eixo horizontal principal (somente dentro da circunferência)
        x_diam = np.linspace(-1, 1, 1000)
        y_diam = np.zeros_like(x_diam)

        self.ax.plot(x_diam,
                    y_diam,
                    color='blue',
                    linewidth=0.8)

        self.ax.set_facecolor('white')
        self.ax.set_aspect('equal', adjustable='datalim')
        self.ax.set_xmargin(0.08)
        self.ax.set_ymargin(0.08)

        
        # ---- remover moldura quadrada ----
        self.ax.set_frame_on(False)
        
        for spine in self.ax.spines.values():
            spine.set_visible(False)
        self.ax.set_xticks([])
        self.ax.set_yticks([])
        # ---- remover fundo da figure (retângulo externo) ----
        self.fig.patch.set_visible(False)
        

        # ======================================
        # Escala angular externa estruturada
        # ======================================

        # --- raios estruturais ---
        r_gamma_text = 1.03
        r_separator = 1.06
        r_separator_2 = 1.12
        r_tau_text = 1.09

        # ---- posição central das marcas ----
        r_mid = (r_gamma_text + r_tau_text) / 2
        tick_half_length = 0.007

        r_tick_inner = r_mid - tick_half_length
        r_tick_outer = r_mid + tick_half_length

        # --- circunferência separadora ---
        theta_full = np.linspace(0, 2*np.pi, 1000)

        separator_line, = self.ax.plot(
            r_separator*np.cos(theta_full),
            r_separator*np.sin(theta_full),
            color='orange',
            linewidth=0.6, linestyle='--',
            zorder=5   # <-- importante
        )

        # --- circunferência separadora 2 ---
        theta_full_2 = np.linspace(0, 2*np.pi, 1000)

        separator_line_2, = self.ax.plot(
            r_separator_2*np.cos(theta_full_2),
            r_separator_2*np.sin(theta_full_2),
            color='black',
            linewidth=0.6, linestyle='-',
            zorder=5   # <-- importante
        )


        # --- apenas as linhas radiais (a cada 2°) ---
        for deg in range(-180, 180, 2):
            rad = np.deg2rad(deg)
            self.ax.plot(
                [r_tick_inner*np.cos(rad), r_tick_outer*np.cos(rad)],
                [r_tick_inner*np.sin(rad), r_tick_outer*np.sin(rad)],
                color='orange',
                linewidth=0.6,
                zorder=3
            )

        # --- textos (a cada 10°) ---
        # helper: compute tangential rotation in degrees and keep text upright
        def _tangential_rotation(rad, offset_deg=90):
            deg = np.degrees(rad) + offset_deg
            # normalize to [-180,180)
            deg = ((deg + 180) % 360) - 180
            # keep within [-90,90] for readability
            if deg > 90:
                deg -= 180
            if deg <= -90:
                deg += 180
            return deg

        for deg in range(-180, 180, 10):
            rad = np.deg2rad(deg)
            gamma = np.exp(1j * rad)

            # ângulo de reflexão
            angle_gamma = deg

            # coeficiente de transmissão
            tau = 1 + gamma
            angle_tau = np.rad2deg(np.angle(tau))

            # texto ∠Γ (vermelho) - alinhado tangencialmente
            rot_gamma = _tangential_rotation(rad)
            self.ax.text(r_gamma_text*np.cos(rad),
                         r_gamma_text*np.sin(rad),
                         f"{angle_gamma:.0f}°",
                         ha='center',
                         va='center',
                         fontsize=7,
                         color='red',
                         rotation=rot_gamma,
                         rotation_mode='anchor')

            # texto ∠τ (azul) - alinhado tangencialmente
            rot_tau = _tangential_rotation(rad)
            self.ax.text(r_tau_text*np.cos(rad),
                         r_tau_text*np.sin(rad),
                         f"{angle_tau:.0f}°",
                         ha='center',
                         va='center',
                         fontsize=6,
                         color='blue',
                         rotation=rot_tau,
                         rotation_mode='anchor')

        # --- nova circunferência para escala em comprimentos de onda (λ) ---
        # esta escala marca frações do comprimento de onda: de 0 até ~0.498 λ
        # cada 0.002 λ desenhamos uma linha; a cada 0.01 λ escrevemos um rótulo
        r_lambda = r_separator_2 + 0.06

        # guardar raio da circunferência roxa para uso posterior
        self.r_lambda = r_lambda

        theta_full_lambda = np.linspace(0, 2*np.pi, 1000)
        self.ax.plot(r_lambda*np.cos(theta_full_lambda),
                     r_lambda*np.sin(theta_full_lambda),
                     color='purple', linewidth=0.6, linestyle='--')

        # ticks a cada 0.002 λ — ajustar tamanho/espessura igual às laranjas
        f_ticks = np.arange(0.0, 0.498 + 1e-12, 0.002)
        # comprimento das marcas das laranjas
        mark_len = r_tick_outer - r_tick_inner
        half_len = mark_len / 2.0
        # ajustar para que a circunferência roxa fique exatamente no meio das linhas
        tick_inner = r_lambda - half_len
        tick_outer = r_lambda + half_len
        for f in f_ticks:
            # 0 começar ao oeste (pi) e aumentar no sentido horário -> subtrai o ângulo
            rad = np.pi - 4 * np.pi * f
            x1, y1 = tick_inner * np.cos(rad), tick_inner * np.sin(rad)
            x2, y2 = tick_outer * np.cos(rad), tick_outer * np.sin(rad)
            self.ax.plot([x1, x2], [y1, y2], color='purple', linewidth=0.6, zorder=3)

        # rótulos a cada 0.01 λ
        f_labels = np.arange(0.0, 0.498 + 1e-12, 0.01)
        label_r = r_lambda + 0.03
        for f in f_labels:
            # 0 começar ao oeste (pi) e aumentar no sentido horário
            rad = np.pi - 4 * np.pi * f
            x_t, y_t = label_r * np.cos(rad), label_r * np.sin(rad)
            # formato '0.01λ' - alinhar tangencialmente à circunferência
            rot_lab = _tangential_rotation(rad)
            self.ax.text(x_t, y_t, f"{f:.2f}λ", fontsize=6, ha='center', va='center', color='purple', rotation=rot_lab, rotation_mode='anchor')

        # --- escala λ adicional: mantemos apenas os rótulos (sem circunferência/linhas verdes)
        r_lambda_ccw = r_separator_2 + (r_lambda - r_separator_2) * 0.5
        # rótulos a cada 0.01 λ, posicionados ligeiramente para dentro do anel
        f_labels_ccw = np.arange(0.0, 0.498 + 1e-12, 0.01)
        label_r_ccw = r_lambda_ccw - 0.002
        for f in f_labels_ccw:
            # 0 no oeste, valores aumentam anti-horário
            rad = np.pi + 4 * np.pi * f
            x_t, y_t = label_r_ccw * np.cos(rad), label_r_ccw * np.sin(rad)
            rot_lab_ccw = _tangential_rotation(rad)
            self.ax.text(x_t, y_t, f"{f:.2f}λ", fontsize=6, ha='center', va='center', color='green', rotation=rot_lab_ccw, rotation_mode='anchor')

        # --- escala SWR linear abaixo da carta ---
        # mapeamento: |Gamma| = (SWR - 1) / (SWR + 1)
        # como queremos a escala da esquerda para o centro, usamos x = -|Gamma|
        y_swr_scale = -1.36
        self.swr_scale_y = y_swr_scale

        # linha base: do centro (x=0, SWR=1) até a borda esquerda (x=-1, SWR->inf)
        self.ax.plot([0.0, -1.0], [y_swr_scale, y_swr_scale], color='black', linewidth=0.8, zorder=4)

        # escala SWR superior (valores principais com rótulo + secundários sem rótulo)
        swr_values = [100.0, 40.0, 20.0, 10.0, 5.0, 4.0, 3.0, 2.5, 2.0, 1.8, 1.6, 1.4, 1.2, 1.1]
        swr_minor_values = [30, 18.0, 16.0, 14.0, 12.0, 9.0, 8.0, 7.0, 6.0, 4.5, 3.8, 3.6,
                            3.4, 3.2, 2.9, 2.8, 2.7, 2.6, 2.4, 2.3, 2.2, 
                            2.1, 1.9, 1.7, 1.5, 1.3, 1.15] 
        tick_h_major = 0.024
        tick_h_minor = 0.014

        # tracejados intermediários (somente para cima da linha base)
        for swr in swr_minor_values:
            gamma_mag = (swr - 1.0) / (swr + 1.0)
            x_tick = -gamma_mag
            self.ax.plot(
                [x_tick, x_tick],
                [y_swr_scale, y_swr_scale + tick_h_minor],
                color='black', linewidth=0.6, linestyle='--', zorder=5
            )

        for swr in swr_values:
            gamma_mag = (swr - 1.0) / (swr + 1.0)
            x_tick = -gamma_mag
            # marcas principais: só na parte superior da linha
            self.ax.plot([x_tick, x_tick], [y_swr_scale, y_swr_scale + tick_h_major], color='black', linewidth=0.75, zorder=6)

            label = f"{int(swr)}" if float(swr).is_integer() else f"{swr:.1f}"
            # rótulos em cima das marcas/tracejados
            t = self.ax.text(x_tick, y_swr_scale + tick_h_major + 0.008, label, fontsize=7, ha='center', va='bottom', color='black')
            try:
                t.set_gid('fixed_fontsize')
            except Exception:
                pass

        # escala dBS inferior (mantém mesma lógica de marcas principais e secundárias)
        # relação adotada: dBS = 20*log10(SWR)  => SWR = 10**(dBS/20)
        dbs_values = [40.0, 30.0, 20.0, 15.0, 10.0, 8.0, 6.0, 5.0, 4.0, 3.0, 2.0, 1.0]
        dbs_minor_values = [28.0, 26.0, 24.0, 22.0, 19.0, 18.0, 17.0, 16.0, 14.0, 13.0, 12.0, 11.0, 9.0, 7.0, 5.5, 4.5, 
                            3.5, 2.5, 1.5, 0.5]

        # secundárias sem rótulo (parte inferior)
        for dbs in dbs_minor_values:
            swr = 10.0 ** (dbs / 20.0)
            gamma_mag = (swr - 1.0) / (swr + 1.0)
            x_tick = -gamma_mag
            self.ax.plot(
                [x_tick, x_tick],
                [y_swr_scale, y_swr_scale - tick_h_minor],
                color='black', linewidth=0.6, linestyle='--', zorder=5
            )

        # principais com rótulo (parte inferior)
        for dbs in dbs_values:
            swr = 10.0 ** (dbs / 20.0)
            gamma_mag = (swr - 1.0) / (swr + 1.0)
            x_tick = -gamma_mag
            self.ax.plot([x_tick, x_tick], [y_swr_scale, y_swr_scale - tick_h_major], color='black', linewidth=0.75, zorder=6)

            label = f"{int(dbs)}" if float(dbs).is_integer() else f"{dbs:.1f}"
            td = self.ax.text(x_tick, y_swr_scale - tick_h_major - 0.008, label, fontsize=7, ha='center', va='top', color='black')
            try:
                td.set_gid('fixed_fontsize')
            except Exception:
                pass

        # ==============================
        # Escalas na parte DIREITA
        # ==============================
        # linha base da metade direita
        self.ax.plot([0.0, 1.0], [y_swr_scale, y_swr_scale], color='black', linewidth=0.8, zorder=4)

        # Superior direita: ATTEN. (dB) baseado em |Gamma|
        # ATTEN = 10*log10(|Gamma|)
        # ATTEN (dB) = -10*log10(|Gamma|)
        # => |Gamma| = 10^(-ATTEN/10)
        atten_major = [15.0, 10.0, 7.0, 5.0, 4.0, 3.0, 2.0, 1.0]
        atten_minor = [14.0, 13.0, 12.0, 11.0, 9.5, 9.0, 8.5, 8.0, 7.5, 6.5, 6.0, 5.5,
                   4.8, 4.6, 4.4, 4.2, 3.8, 3.6, 3.4, 3.2, 2.8, 2.6, 2.4, 2.2,
                   1.8, 1.6, 1.4, 1.2, 0.8, 0.6, 0.4, 0.2]

        for att in atten_minor:
            gamma_mag = 10.0 ** (-att / 10.0)
            # esquerda->direita: ATTEN decrescente (15 ... 1)
            x_tick = gamma_mag
            self.ax.plot(
                [x_tick, x_tick],
                [y_swr_scale, y_swr_scale + tick_h_minor],
                color='black', linewidth=0.6, linestyle='--', zorder=5
            )

        for att in atten_major:
            gamma_mag = 10.0 ** (-att / 10.0)
            # esquerda->direita: ATTEN decrescente (15 ... 1)
            x_tick = gamma_mag
            self.ax.plot([x_tick, x_tick], [y_swr_scale, y_swr_scale + tick_h_major], color='black', linewidth=0.75, zorder=6)

            label = f"{int(att)}" if float(att).is_integer() else f"{att:.1f}"
            ta = self.ax.text(x_tick, y_swr_scale + tick_h_major + 0.008, label, fontsize=7, ha='center', va='bottom', color='black')
            try:
                ta.set_gid('fixed_fontsize')
            except Exception:
                pass

        # Inferior direita: S.W.R. LOSS COEFF.
        # Lsw = (1 + |Gamma|^2)/(1 - |Gamma|^2)
        # => |Gamma| = sqrt((Lsw - 1)/(Lsw + 1))
        loss_major = [1.1, 1.2, 1.3, 1.4, 1.6, 1.8, 2.0, 3.0, 4.0, 5.0, 10.0, 20.0]
        loss_minor = [1.02, 1.04, 1.06, 1.08, 1.12, 1.14, 1.16, 1.18,
                  1.25, 1.35, 1.5, 1.7, 1.9, 2.2, 2.4, 2.6, 2.8,
                  3.5, 4.5, 6.0, 7.0, 8.0, 9.0, 15.0, 40.0]

        for loss in loss_minor:
            gamma_mag = np.sqrt(max(0.0, (loss - 1.0) / (loss + 1.0)))
            x_tick = gamma_mag
            self.ax.plot(
                [x_tick, x_tick],
                [y_swr_scale, y_swr_scale - tick_h_minor],
                color='black', linewidth=0.6, linestyle='--', zorder=5
            )

        for loss in loss_major:
            gamma_mag = np.sqrt(max(0.0, (loss - 1.0) / (loss + 1.0)))
            x_tick = gamma_mag
            self.ax.plot([x_tick, x_tick], [y_swr_scale, y_swr_scale - tick_h_major], color='black', linewidth=0.75, zorder=6)

            label = f"{int(loss)}" if float(loss).is_integer() else f"{loss:.1f}"
            tl = self.ax.text(x_tick, y_swr_scale - tick_h_major - 0.008, label, fontsize=7, ha='center', va='top', color='black')
            try:
                tl.set_gid('fixed_fontsize')
            except Exception:
                pass

        # extremidade direita (infinito para loss coeff)
        self.ax.plot([1.0, 1.0], [y_swr_scale, y_swr_scale - tick_h_major], color='black', linewidth=0.8, zorder=6)
        t_inf_right = self.ax.text(1.0, y_swr_scale - tick_h_major - 0.008, "∞", fontsize=7, ha='center', va='top', color='black')
        t_att = self.ax.text(1.06, y_swr_scale + tick_h_major + 0.008, "ATTEN. (dB)", fontsize=8, ha='left', va='bottom', color='black')
        t_loss = self.ax.text(1.06, y_swr_scale - tick_h_major - 0.008, "S.W.R. LOSS COEFF.", fontsize=8, ha='left', va='top', color='black')
        try:
            t_inf_right.set_gid('fixed_fontsize')
            t_att.set_gid('fixed_fontsize')
            t_loss.set_gid('fixed_fontsize')
        except Exception:
            pass

        # extremidade esquerda: SWR tende ao infinito
        self.ax.plot([-1.0, -1.0], [y_swr_scale, y_swr_scale + tick_h_major], color='black', linewidth=0.8, zorder=6)
        t_inf = self.ax.text(-1.0, y_swr_scale + tick_h_major + 0.008, "∞", fontsize=7, ha='center', va='bottom', color='black')
        t_title = self.ax.text(-1.06, y_swr_scale + tick_h_major + 0.008, "SWR", fontsize=8, ha='right', va='bottom', color='black')
        t_dbs = self.ax.text(-1.06, y_swr_scale - tick_h_major - 0.008, "dBS", fontsize=8, ha='right', va='top', color='black')
        try:
            t_inf.set_gid('fixed_fontsize')
            t_title.set_gid('fixed_fontsize')
            t_dbs.set_gid('fixed_fontsize')
        except Exception:
            pass

        # --- linha 2: RETURN LOSS [dB] / REFLECTION COEFFICIENT, P (lado esquerdo) ---
        y_scale2 = y_swr_scale - 0.16
        self.scale2_y = y_scale2

        # linha base da 2a escala (somente do centro para a esquerda)
        self.ax.plot([0.0, -1.0], [y_scale2, y_scale2], color='black', linewidth=0.8, zorder=4)

        # superior: RETURN LOSS [dB] = -20log10(|Gamma|)
        rl_major = [0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0, 12.0, 14.0, 20.0, 30.0]
        rl_minor = [0.2, 0.4, 0.6, 0.8, 1.2, 1.4, 1.6, 1.8,
                    2.2, 2.4, 2.6, 2.8, 3.2, 3.4, 3.6, 3.8,
                    4.2, 4.4, 4.6, 4.8, 5.5, 6.5, 7.5, 8.5,
                    9.5, 11.0, 13.0, 15.0, 16.0, 17.0, 18.0, 19.0, 22.0, 24.0, 26.0, 28.0]

        for rl in rl_minor:
            gamma_mag = 10.0 ** (-rl / 20.0)
            x_tick = -gamma_mag
            self.ax.plot([x_tick, x_tick], [y_scale2, y_scale2 + tick_h_minor], color='black', linewidth=0.6, linestyle='--', zorder=5)

        for rl in rl_major:
            gamma_mag = 10.0 ** (-rl / 20.0)
            x_tick = -gamma_mag
            self.ax.plot([x_tick, x_tick], [y_scale2, y_scale2 + tick_h_major], color='black', linewidth=0.75, zorder=6)

            label = f"{int(rl)}" if float(rl).is_integer() else f"{rl:.1f}"
            trl = self.ax.text(x_tick, y_scale2 + tick_h_major + 0.008, label, fontsize=7, ha='center', va='bottom', color='black')
            try:
                trl.set_gid('fixed_fontsize')
            except Exception:
                pass

        # infinito no centro da escala superior
        t_rl_inf = self.ax.text(0.0, y_scale2 + tick_h_major + 0.008, "∞", fontsize=7, ha='center', va='bottom', color='black')

        # inferior: REFLECTION COEFFICIENT, P = |Gamma|^2
        p_major = [1.0, 0.9, 0.8, 0.7, 0.6, 0.5, 0.4, 0.3, 0.2, 0.1, 0.05, 0.01]
        p_minor = [0.95, 0.85, 0.75, 0.65, 0.55, 0.48, 0.46, 0.44, 0.42, 0.38, 0.36, 0.34, 0.32, 
                   0.28, 0.26, 0.24, 0.22, 0.18, 0.16, 0.14, 0.12, 0.09,
                   0.08, 0.07, 0.06, 0.04, 0.03, 0.02, 0.005]

        for p in p_minor:
            gamma_mag = np.sqrt(max(0.0, p))
            x_tick = -gamma_mag
            self.ax.plot([x_tick, x_tick], [y_scale2, y_scale2 - tick_h_minor], color='black', linewidth=0.6, linestyle='--', zorder=5)

        for p in p_major:
            gamma_mag = np.sqrt(max(0.0, p))
            x_tick = -gamma_mag
            self.ax.plot([x_tick, x_tick], [y_scale2, y_scale2 - tick_h_major], color='black', linewidth=0.75, zorder=6)

            if p == 0.0:
                label = "0"
            elif p >= 0.1:
                label = f"{p:.1f}"
            else:
                label = f"{p:.2f}".rstrip('0').rstrip('.')

            tp = self.ax.text(x_tick, y_scale2 - tick_h_major - 0.008, label, fontsize=7, ha='center', va='top', color='black')
            try:
                tp.set_gid('fixed_fontsize')
            except Exception:
                pass

        # títulos da linha 2 à esquerda
        t_rl_title = self.ax.text(-1.06, y_scale2 + tick_h_major + 0.008, "RETURN LOSS [dB]", fontsize=8, ha='right', va='bottom', color='black')
        t_p_title = self.ax.text(-1.06, y_scale2 - tick_h_major - 0.008, "REFLECTION COEFFICIENT, P", fontsize=8, ha='right', va='top', color='black')
        try:
            t_rl_inf.set_gid('fixed_fontsize')
            t_rl_title.set_gid('fixed_fontsize')
            t_p_title.set_gid('fixed_fontsize')
        except Exception:
            pass

        # --- linha 2 (lado direito): RFL. LOSS / S.W. PEAK ---
        # linha base da 2a escala no lado direito
        self.ax.plot([0.0, 1.0], [y_scale2, y_scale2], color='black', linewidth=0.8, zorder=4)

        # superior direita: RFL. LOSS [dB] = -10log10(1 - |Gamma|^2)
        # => |Gamma| = sqrt(1 - 10^(-RFL/10))
        # Valores principais conforme referência visual
        rfl_major = [0.1, 0.2, 0.4, 0.6, 0.8, 1.0, 1.5, 2.0, 3.0, 4.0, 5.0, 6.0, 10.0, 15.0]
        rfl_minor = [0.02, 0.04, 0.06, 0.08, 0.15, 0.3, 0.5, 0.7, 0.9, 1.1, 1.2, 1.3, 1.4, 1.6, 1.7, 1.8, 1.9, 2.2, 2.4,
                    2.6, 2.8, 3.2, 3.4, 3.6, 3.8, 4.5, 5.5, 6.0, 7.0 , 8.0, 9.0]

        # marca de zero na origem da metade direita (deslocada para não sobrepor o ∞ da esquerda)
        t_rfl_zero = self.ax.text(0.02, y_scale2 + tick_h_major + 0.008, "0", fontsize=7, ha='left', va='bottom', color='black')

        for rfl in rfl_minor:
            gamma_mag = np.sqrt(max(0.0, 1.0 - 10.0 ** (-rfl / 10.0)))
            x_tick = gamma_mag
            self.ax.plot([x_tick, x_tick], [y_scale2, y_scale2 + tick_h_minor], color='black', linewidth=0.6, linestyle='--', zorder=5)

        for rfl in rfl_major:
            gamma_mag = np.sqrt(max(0.0, 1.0 - 10.0 ** (-rfl / 10.0)))
            x_tick = gamma_mag
            self.ax.plot([x_tick, x_tick], [y_scale2, y_scale2 + tick_h_major], color='black', linewidth=0.75, zorder=6)

            label = f"{int(rfl)}" if float(rfl).is_integer() else f"{rfl:.1f}"
            trfl = self.ax.text(x_tick, y_scale2 + tick_h_major + 0.008, label, fontsize=7, ha='center', va='bottom', color='black')
            try:
                trfl.set_gid('fixed_fontsize')
            except Exception:
                pass

        t_rfl_inf = self.ax.text(1.0, y_scale2 + tick_h_major + 0.008, "∞", fontsize=7, ha='center', va='bottom', color='black')

        # inferior direita: S.W. PEAK (CONST. P) = sqrt(SWR)
        # SWR = (1+|Gamma|)/(1-|Gamma|) => peak = sqrt(SWR)
        # => |Gamma| = (peak^2 - 1)/(peak^2 + 1)
        peak_major = [1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 1.8, 1.9, 2.0, 2.5, 3.0, 4.0, 5.0, 10.0]
        peak_minor = [1.02, 1.04, 1.06, 1.08, 1.12, 1.14, 1.16, 1.18, 1.22, 1.24, 1.26, 1.28, 1.32, 1.34, 1.36, 1.38, 
                        1.42, 1.44, 1.46, 1.48, 1.55, 1.65, 1.75, 1.85, 1.95, 2.1, 2.2, 2.3, 2.4, 2.6, 2.7, 2.8, 2.9, 
                        3.2, 3.4, 3.6, 3.8, 4.5, 6.0, 7.0, 8.0, 9.0, 100.0]

        for peak in peak_minor:
            gamma_mag = (peak * peak - 1.0) / (peak * peak + 1.0)
            x_tick = max(0.0, min(1.0, gamma_mag))
            self.ax.plot([x_tick, x_tick], [y_scale2, y_scale2 - tick_h_minor], color='black', linewidth=0.6, linestyle='--', zorder=5)

        for peak in peak_major:
            gamma_mag = (peak * peak - 1.0) / (peak * peak + 1.0)
            x_tick = max(0.0, min(1.0, gamma_mag))
            self.ax.plot([x_tick, x_tick], [y_scale2, y_scale2 - tick_h_major], color='black', linewidth=0.75, zorder=6)

            label = f"{int(peak)}" if float(peak).is_integer() else f"{peak:.1f}"
            # desloca levemente o "1" para evitar sobreposição com o "0" do lado esquerdo
            x_lbl = x_tick + 0.02 if abs(x_tick) < 1e-9 else x_tick
            tpk = self.ax.text(x_lbl, y_scale2 - tick_h_major - 0.008, label, fontsize=7, ha='center', va='top', color='black')
            try:
                tpk.set_gid('fixed_fontsize')
            except Exception:
                pass

        t_peak_inf = self.ax.text(1.0, y_scale2 - tick_h_major - 0.008, "∞", fontsize=7, ha='center', va='top', color='black')

        t_rfl_title = self.ax.text(1.06, y_scale2 + tick_h_major + 0.008, "RFL. LOSS [dB]", fontsize=8, ha='left', va='bottom', color='black')
        t_peak_title = self.ax.text(1.06, y_scale2 - tick_h_major - 0.008, "S.W. PEAK (CONST. P)", fontsize=8, ha='left', va='top', color='black')
        try:
            t_rfl_zero.set_gid('fixed_fontsize')
            t_rfl_inf.set_gid('fixed_fontsize')
            t_peak_inf.set_gid('fixed_fontsize')
            t_rfl_title.set_gid('fixed_fontsize')
            t_peak_title.set_gid('fixed_fontsize')
        except Exception:
            pass

        # --- linha 3: RFL. COEFF / TRANSM. COEFF (somente superior) ---
        y_scale3 = y_scale2 - 0.16
        self.scale3_y = y_scale3

        # linha base esquerda e direita da linha 3
        self.ax.plot([0.0, -1.0], [y_scale3, y_scale3], color='black', linewidth=0.8, zorder=4)
        self.ax.plot([0.0, 1.0], [y_scale3, y_scale3], color='black', linewidth=0.8, zorder=4)

        # lado esquerdo superior: RFL. COEFF, E OR I: |Gamma|
        g_major = [1.0, 0.9, 0.8, 0.7, 0.6, 0.5, 0.4, 0.3, 0.2, 0.1, 0.05]
        g_minor = [0.02, 0.04, 0.06, 0.08, 0.12, 0.14, 0.16, 0.18, 0.22, 0.24, 0.26, 0.28, 0.32, 0.34, 0.36, 0.38, 
                   0.42, 0.44, 0.46, 0.48, 0.52, 0.54, 0.56, 0.58, 0.62, 0.64, 0.66, 0.68, 0.72, 0.74, 0.76, 0.78, 
                   0.82, 0.84, 0.86, 0.88, 0.92, 0.94, 0.96, 0.98]

        for g in g_minor:
            x_tick = -g
            self.ax.plot([x_tick, x_tick], [y_scale3, y_scale3 + tick_h_minor], color='black', linewidth=0.6, linestyle='--', zorder=5)

        for g in g_major:
            x_tick = -g
            self.ax.plot([x_tick, x_tick], [y_scale3, y_scale3 + tick_h_major], color='black', linewidth=0.75, zorder=6)

            if g == 0.0:
                label = "0"
            elif g >= 0.1:
                label = f"{g:.1f}"
            else:
                label = f"{g:.2f}".rstrip('0').rstrip('.')

            tg = self.ax.text(x_tick, y_scale3 + tick_h_major + 0.008, label, fontsize=7, ha='center', va='bottom', color='black')
            try:
                tg.set_gid('fixed_fontsize')
            except Exception:
                pass

        # lado direito superior: TRANSM. COEFF, P = 1 - |Gamma|^2
        tp_major = [0.99, 0.95, 0.9, 0.8, 0.7, 0.6, 0.5, 0.4, 0.3, 0.2, 0.1, 0.0]
        tp_minor = [0.995, 0.98, 0.97, 0.96, 0.94, 0.93, 0.92, 0.91, 0.85, 0.75, 0.65,
                    0.55, 0.45, 0.35, 0.25, 0.15, 0.05]

        for p in tp_minor:
            gamma_mag = np.sqrt(max(0.0, 1.0 - p))
            x_tick = gamma_mag
            self.ax.plot([x_tick, x_tick], [y_scale3, y_scale3 + tick_h_minor], color='black', linewidth=0.6, linestyle='--', zorder=5)

        for p in tp_major:
            gamma_mag = np.sqrt(max(0.0, 1.0 - p))
            x_tick = gamma_mag
            self.ax.plot([x_tick, x_tick], [y_scale3, y_scale3 + tick_h_major], color='black', linewidth=0.75, zorder=6)

            if p == 0.0:
                label = "0"
            elif p > 0.9:
                label = f"{p:.2f}"
            else:
                label = f"{p:.1f}".rstrip('0').rstrip('.')

            tp = self.ax.text(x_tick, y_scale3 + tick_h_major + 0.008, label, fontsize=7, ha='center', va='bottom', color='black')
            try:
                tp.set_gid('fixed_fontsize')
            except Exception:
                pass

        # títulos da linha 3
        t_g_title = self.ax.text(-1.06, y_scale3 + tick_h_major + 0.008, "RFL. COEFF, E OR I", fontsize=8, ha='right', va='bottom', color='black')
        t_tp_title = self.ax.text(1.06, y_scale3 + tick_h_major + 0.008, "TRANSM. COEFF, P", fontsize=8, ha='left', va='bottom', color='black')
        try:
            t_g_title.set_gid('fixed_fontsize')
            t_tp_title.set_gid('fixed_fontsize')
        except Exception:
            pass

        # --- linha 4 (única): TRANSM. COEFF, E OR I = |1+Γ| ---
        y_scale4 = y_scale3 - 0.08
        self.scale4_y = y_scale4

        # linha base contínua de -1 a +1
        self.ax.plot([-1.0, 1.0], [y_scale4, y_scale4], color='black', linewidth=0.8, zorder=4)

        # mapeamento linear da escala: valor v em [0,2] -> x = v - 1
        # major a cada 0.1 e minor a cada 0.02 (sem repetir majors)
        v_major = [
            0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9,
            1.0, 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 1.8, 1.9, 2.0
        ]
        v_minor = [
            0.02, 0.04, 0.06, 0.08,
            0.12, 0.14, 0.16, 0.18,
            0.22, 0.24, 0.26, 0.28,
            0.32, 0.34, 0.36, 0.38,
            0.42, 0.44, 0.46, 0.48,
            0.52, 0.54, 0.56, 0.58,
            0.62, 0.64, 0.66, 0.68,
            0.72, 0.74, 0.76, 0.78,
            0.82, 0.84, 0.86, 0.88,
            0.92, 0.94, 0.96, 0.98,
            1.02, 1.04, 1.06, 1.08,
            1.12, 1.14, 1.16, 1.18,
            1.22, 1.24, 1.26, 1.28,
            1.32, 1.34, 1.36, 1.38,
            1.42, 1.44, 1.46, 1.48,
            1.52, 1.54, 1.56, 1.58,
            1.62, 1.64, 1.66, 1.68,
            1.72, 1.74, 1.76, 1.78,
            1.82, 1.84, 1.86, 1.88,
            1.92, 1.94, 1.96, 1.98
        ]

        # secundárias (para baixo)
        for v in v_minor:
            x_tick = v - 1.0
            self.ax.plot([x_tick, x_tick], [y_scale4, y_scale4 - tick_h_minor], color='black', linewidth=0.6, linestyle='--', zorder=5)

        # principais + rótulos (para baixo)
        for v in v_major:
            x_tick = v - 1.0
            self.ax.plot([x_tick, x_tick], [y_scale4, y_scale4 - tick_h_major], color='black', linewidth=0.75, zorder=6)

            if float(v).is_integer():
                label = f"{int(v)}"
            else:
                label = f"{v:.1f}"

            tv = self.ax.text(x_tick, y_scale4 - tick_h_major - 0.008, label, fontsize=7, ha='center', va='top', color='black')
            try:
                tv.set_gid('fixed_fontsize')
            except Exception:
                pass

        t_line4 = self.ax.text(-1.06, y_scale4, "TRANSM. COEFF, E OR I", fontsize=8, ha='right', va='center', color='black')
        try:
            t_line4.set_gid('fixed_fontsize')
        except Exception:
            pass

        # linha vertical central das escalas + seta e texto CENTER
        center_top = y_swr_scale + tick_h_major + 0.03
        center_bottom = y_scale3
        self.ax.plot([0.0, 0.0], [center_top, center_bottom], color='black', linewidth=0.8, zorder=7)
        self.ax.annotate(
            "",
            xy=(0.0, y_scale3),
            xytext=(0.0, y_scale3 - 0.028),
            arrowprops=dict(arrowstyle='-|>', color='black', linewidth=0.8),
            zorder=8
        )
        t_center = self.ax.text(0.0, y_scale3 - 0.04, "CENTER", fontsize=7, ha='center', va='top', color='black')
        try:
            t_center.set_gid('fixed_fontsize')
        except Exception:
            pass

        self._capture_base_limits()
        self._apply_zoom()

        self._blit_bg = None  # invalida cache ao redesenhar a carta
        self._last_coord_label = None


    def plot_impedance(self, Z0, RL, XL):
        self.draw_chart()

        zL = (RL + 1j * XL) / Z0
        gamma = (zL - 1) / (zL + 1)

        # guardar último gamma plotado para uso do botão 'Avançar'
        self.last_gamma = gamma
        self.last_z = zL

        # Ponto fixo da carga
        self.ax.plot(np.real(gamma),
                    np.imag(gamma),
                    'bo', markersize=7,
                    label="ΓL")
        # não animar aqui: apenas plotar a bolinha azul (Impedância Normalizada)

        self.draw_idle()

    def plot_swr(self, gamma=None):
        # desenha a circunferência SWR (estática) para o gamma fornecido ou último
        if gamma is None:
            gamma = getattr(self, 'last_gamma', None)
        if gamma is None:
            self.clear_vertical_guides()
            return

        radius = abs(gamma)

        # remover círculo anterior se existir
        if hasattr(self, 'swr_circle') and getattr(self, 'swr_circle') is not None:
            try:
                self.swr_circle.remove()
            except Exception:
                pass
            self.swr_circle = None

        theta = np.linspace(0, 2*np.pi, 800)
        self.swr_circle, = self.ax.plot(radius*np.cos(theta), radius*np.sin(theta), linestyle='--', linewidth=1.0, color='blue')
        self._mark_deletable_line(self.swr_circle, self._new_delete_group_id('swr'))
        
        # Calcular e exibir SWR
        gamma_mag = abs(gamma)
        if gamma_mag < 1.0:  # SWR é definido apenas para |Γ| < 1
            swr = (1 + gamma_mag) / (1 - gamma_mag)
            
            self._res_swr = (gamma_mag, swr)

        if getattr(self, 'vertical_tool_enabled', False):
            self.draw_vertical_guides_for_swr(gamma)
        else:
            self.clear_vertical_guides()
        
        self.draw_idle()


    def compute_vmax_vmin(self, l_lambda):
        # calcula quantos graus e quantas vezes as extremidades direita/esquerda
        # são cruzadas quando giramos o ponto z_c em sentido horário por l_lambda*720°
        if self.last_gamma is None:
            return None

        start_angle_deg = (np.degrees(np.angle(self.last_gamma))) % 360.0
        rotation_total = float(l_lambda) * 720.0

        # graus necessários para chegar à extremidade direita (0°) seguindo sentido horário
        d_right_first = start_angle_deg % 360.0
        # graus necessários para chegar à extremidade esquerda (180°)
        d_left_first = (start_angle_deg - 180.0) % 360.0

        def count_and_list(d_first):
            if rotation_total < d_first - 1e-9:
                return 0, []
            remaining = rotation_total - d_first
            count = 1 + int(np.floor(remaining / 360.0 + 1e-12))
            raw = [d_first + n * 360.0 for n in range(count) if d_first + n * 360.0 <= rotation_total + 1e-9]
            lst = [float(round(x, 2)) for x in raw]
            return count, lst

        right_count, right_list = count_and_list(d_right_first)
        left_count, left_list = count_and_list(d_left_first)

        s = f"Rotação total = {rotation_total:.2f}°\nInício (∠Γ) = {start_angle_deg:.2f}°\n\n"

        # Vmáx (direita)
        vm_right_count = right_count
        vm_right_vals = right_list
        vm_right_lambdas = [round(v/720.0, 6) for v in vm_right_vals]
        if vm_right_count == 1:
            s += f"Vmáx: 1 valor\n"
        else:
            s += f"Vmáx: {vm_right_count} valores\n"
        s += f"Cortes em graus: {vm_right_vals}\n"
        s += f"Cortes em λ: {vm_right_lambdas} λ\n\n"

        # Vmín (esquerda)
        vm_left_count = left_count
        vm_left_vals = left_list
        vm_left_lambdas = [round(v/720.0, 6) for v in vm_left_vals]
        if vm_left_count == 1:
            s += f"Vmín: 1 valor\n"
        else:
            s += f"Vmín: {vm_left_count} valores\n"
        s += f"Cortes em graus: {vm_left_vals}\n"
        s += f"Cortes em λ: {vm_left_lambdas} λ"

        self._res_vm = (rotation_total, start_angle_deg,
                        vm_right_vals, vm_right_lambdas,
                        vm_left_vals, vm_left_lambdas)
        self.draw_idle()
        return s


    def plot_lambda(self, u, l, f):
        # Calcular comprimento de onda e outros parâmetros
        lambda_val = u / f  # comprimento de onda em metros
        l_lambda = l / lambda_val  # comprimento da linha em função de lambda
        l_graus = l_lambda * 720  # comprimento em graus
        
        self._res_lambda = (lambda_val, l_lambda, l_graus)
        self.draw_idle()


    def plot_z_ent(self, l_lambda):
        # Obter o último gamma plotado (ponto azul z_c)
        if self.last_gamma is None:
            return
        
        # Calcular o ângulo em graus: l_lambda * 720°
        angle_deg = l_lambda * 720
        # Converter para radianos
        angle_rad = np.radians(angle_deg)
        
        # Obter ângulo e módulo do gamma original
        original_angle = np.angle(self.last_gamma)
        original_radius = abs(self.last_gamma)
        
        # Girar em sentido horário (subtrair o ângulo)
        new_angle = original_angle - angle_rad
        
        # Calcular o novo ponto gamma (com mesmo raio do círculo SWR, mas ângulo girado)
        new_gamma = original_radius * np.exp(1j * new_angle)
        group_id = self._new_delete_group_id('z_ent')
        
        # Remover ponto anterior se existir
        if self.z_ent_point is not None:
            try:
                self.z_ent_point.remove()
            except Exception:
                pass
            self.z_ent_point = None
        
        # Remover reta anterior se existir
        if self.z_ent_line is not None:
            try:
                self.z_ent_line.remove()
            except Exception:
                pass
            self.z_ent_line = None
        
        # Plotar o novo ponto em vermelho (no círculo SWR)
        self.z_ent_point, = self.ax.plot(np.real(new_gamma), np.imag(new_gamma), 'ro', markersize=7, zorder=6)
        self._mark_deletable_line(self.z_ent_point, group_id)
        
        # Traçar reta do ponto verde (origem 0,0) passando pelo novo ponto até a circunferência externa
        # A reta vai do ponto (0,0) até um ponto na circunferência externa na mesma direção
        # Fator de extensão para ultrapassar os limites da carta (ajuste conforme necessário)
        extension_factor = 1.18  # aumente este valor para estender mais a reta (ex: 2.0, 2.5)
        direction = extension_factor * np.exp(1j * new_angle)
        
        self.z_ent_line, = self.ax.plot(
            [0, np.real(direction)],
            [0, np.imag(direction)],
            color='red', linestyle='-', linewidth=1.2, zorder=6
        )
        self._mark_deletable_line(self.z_ent_line, group_id)
        
        self.draw_idle()


    def plot_lossy_reflection(self, z_m, alpha_np_m, beta_rad_m):
        if self.last_gamma is None:
            return

        gamma_l = self.last_gamma
        z_m = min(float(z_m), 100.0)
        alpha_np_m = float(alpha_np_m)
        beta_rad_m = float(beta_rad_m)

        # Limpar plotagem anterior desta mesma funcionalidade.
        if getattr(self, 'lossy_gamma_line', None) is not None:
            try:
                self.lossy_gamma_line.remove()
            except Exception:
                pass
            self.lossy_gamma_line = None

        if getattr(self, 'lossy_gamma_point', None) is not None:
            try:
                self.lossy_gamma_point.remove()
            except Exception:
                pass
            self.lossy_gamma_point = None

        if getattr(self, 'lossy_gamma_text', None) is not None:
            try:
                self.lossy_gamma_text.remove()
            except Exception:
                pass
            self.lossy_gamma_text = None

        # Garante ~150 pontos por revolução completa na espiral de Γ(z)
        total_phase = 2.0 * abs(beta_rad_m) * abs(z_m)
        steps = int(min(8000, max(200, int(total_phase / (2 * np.pi) * 150) + 200)))
        z_vals = np.linspace(0.0, z_m, steps)
        gamma_vals = gamma_l * np.exp(-2.0 * (alpha_np_m + 1j * beta_rad_m) * z_vals)
        gamma_z = gamma_vals[-1]

        group_id = self._new_delete_group_id('gamma_lossy')

        self.lossy_gamma_line, = self.ax.plot(
            np.real(gamma_vals),
            np.imag(gamma_vals),
            color='crimson',
            linestyle='-',
            linewidth=1.2,
            zorder=7
        )
        self._mark_deletable_line(self.lossy_gamma_line, group_id)

        self.lossy_gamma_point, = self.ax.plot(
            np.real(gamma_z),
            np.imag(gamma_z),
            marker='o',
            color='crimson',
            markersize=6,
            linestyle='None',
            zorder=8
        )
        self._mark_deletable_line(self.lossy_gamma_point, group_id)

        mag_l = abs(gamma_l)
        mag_z = abs(gamma_z)
        ang_l = np.degrees(np.angle(gamma_l))
        ang_z = np.degrees(np.angle(gamma_z))

        self._res_lossy = (z_m, alpha_np_m, beta_rad_m, mag_l, ang_l, mag_z, ang_z)
        self.draw_idle()


    def plot_admittance(self):
        # Plota a admitância normalizada y_c = 1 / z_c, mostra o valor e plota o ponto/oposto no Smith
        if self.last_z is None or self.last_gamma is None:
            return

        # calcular y_c
        try:
            self._res_yc = 1.0 / self.last_z
        except Exception:
            return

        # remover ponto/linha admissão anterior
        if getattr(self, 'yc_point', None) is not None:
            try:
                self.yc_point.remove()
            except Exception:
                pass
            self.yc_point = None
        if getattr(self, 'yc_line', None) is not None:
            try:
                self.yc_line.remove()
            except Exception:
                pass
            self.yc_line = None

        # ponto de admitância no diagrama: Γ_y = -Γ_z (oposto, 180°)
        y_gamma = -self.last_gamma
        group_id = self._new_delete_group_id('yc')
        # plotar ponto que 'corta' o SWR (mesma magnitude, ângulo invertido)
        self.yc_point, = self.ax.plot(np.real(y_gamma), np.imag(y_gamma), 'mo', markersize=7, zorder=7)
        self._mark_deletable_line(self.yc_point, group_id)

        # traçar reta do ponto verde (origem 0,0) até a circunferência externa na direção de y_gamma
        extension_factor = 1.18
        direction = extension_factor * (y_gamma / abs(y_gamma))
        self.yc_line, = self.ax.plot([0, np.real(direction)], [0, np.imag(direction)], color='purple', linestyle='-', linewidth=1.2, zorder=6)
        self._mark_deletable_line(self.yc_line, group_id)

        self.draw_idle()


    def plot_norm_impedance_circle(self, r_norm=1.0, group_id=None):
        if r_norm <= 0:
            return group_id

        # remover circunferencia anterior se existir
        if getattr(self, 'toco_circle', None) is not None:
            try:
                self.toco_circle.remove()
            except Exception:
                pass
            self.toco_circle = None

        center = r_norm / (r_norm + 1.0)
        radius = 1.0 / (r_norm + 1.0)
        theta = np.linspace(0, 2 * np.pi, 800)
        x = center + radius * np.cos(theta)
        y = radius * np.sin(theta)
        self.toco_circle, = self.ax.plot(x, y, color='orange', linestyle='--', linewidth=1.2, zorder=6)
        group_id = self._mark_deletable_line(self.toco_circle, group_id)
        self.draw_idle()
        return group_id


    def plot_toco_parallel_short(self, ref_point=(1.0, 0.0), ref_angle_deg=0.0):
        if self.last_gamma is None:
            return

        group_id = self._new_delete_group_id('toco_parallel')
        group_id = self.plot_norm_impedance_circle(r_norm=1.0, group_id=group_id)

        r_swr = abs(self.last_gamma)
        r_norm = 1.0
        d = r_norm / (r_norm + 1.0)
        r_imp = 1.0 / (r_norm + 1.0)

        # sem intersecao
        if r_swr > (r_imp + d) or r_swr < abs(r_imp - d) or r_swr <= 0:
            return

        # intersecao entre circulos: centro (0,0) e (d,0)
        a = (r_swr * r_swr - r_imp * r_imp + d * d) / (2.0 * d)
        h_sq = r_swr * r_swr - a * a
        if h_sq < 0:
            h_sq = 0
        h = np.sqrt(h_sq)

        points = [complex(a, h), complex(a, -h)]
        if abs(h) < 1e-12:
            points = [complex(a, 0.0)]

        # limpar pontos/labels anteriores
        for p in self.toco_points:
            try:
                p.remove()
            except Exception:
                pass
        self.toco_points = []

        for t in self.toco_labels:
            try:
                t.remove()
            except Exception:
                pass
        self.toco_labels = []

        for ln in self.toco_ab_lines:
            try:
                ln.remove()
            except Exception:
                pass
        self.toco_ab_lines = []

        # plotar pontos A e B
        for idx, g in enumerate(points):
            label = "A" if idx == 0 else "B"
            pt, = self.ax.plot(np.real(g), np.imag(g), 'o', color='orange', markersize=7, zorder=7)
            self.toco_points.append(pt)
            self._mark_deletable_line(pt, group_id)
            ln, = self.ax.plot([0.0, np.real(g)], [0.0, np.imag(g)], color='orange', linestyle='--', linewidth=1.0, zorder=6)
            self.toco_ab_lines.append(ln)
            self._mark_deletable_line(ln, group_id)
            txt = self.ax.text(np.real(g) + 0.02, np.imag(g) + 0.02, label, color='orange', fontsize=8, zorder=7)
            self.toco_labels.append(txt)

        # calcular D e Lₜ por solução (A e B), pareando corretamente
        def _cw_diff(a_from, a_to):
            return (a_from - a_to) % 360.0

        y_gamma = -self.last_gamma
        ang_origin = (np.degrees(np.angle(y_gamma)) + 360.0) % 360.0

        # limpar marcadores anteriores de y_s
        for p in self.toco_ys_points:
            try:
                p.remove()
            except Exception:
                pass
        self.toco_ys_points = []

        for ln in self.toco_ys_lines:
            try:
                ln.remove()
            except Exception:
                pass
        self.toco_ys_lines = []

        solutions = []
        for gamma_pt in points:
            y_pt = (1.0 + gamma_pt) / (1.0 - gamma_pt)   # admitância no ponto
            b_stub = -np.imag(y_pt)                        # susceptância do toco (oposta)
            gamma_stub = (1j * b_stub - 1.0) / (1j * b_stub + 1.0)

            ang_pt = (np.degrees(np.angle(gamma_pt)) + 360.0) % 360.0
            D = _cw_diff(ang_origin, ang_pt) / 720.0

            ang_stub = (np.degrees(np.angle(gamma_stub)) + 360.0) % 360.0
            L = _cw_diff(ref_angle_deg, ang_stub) / 720.0

            solutions.append((D, L, b_stub, gamma_stub))

        for *_, gamma_stub in solutions:
            pt, = self.ax.plot(np.real(gamma_stub), np.imag(gamma_stub),
                               marker='x', color='cyan', markersize=8, linestyle='None', zorder=7)
            self.toco_ys_points.append(pt)
            self._mark_deletable_line(pt, group_id)
            ln, = self.ax.plot([0.0, np.real(gamma_stub)], [0.0, np.imag(gamma_stub)],
                               color='cyan', linestyle='--', linewidth=1.0, zorder=6)
            self.toco_ys_lines.append(ln)
            self._mark_deletable_line(ln, group_id)

        # plotar ponto de referencia (extremo direito para curto, esquerdo para aberto)
        if getattr(self, 'toco_pcc_point', None) is not None:
            try:
                self.toco_pcc_point.remove()
            except Exception:
                pass
            self.toco_pcc_point = None
        self.toco_pcc_point, = self.ax.plot(ref_point[0], ref_point[1], marker='x', color='orange', markersize=8, linestyle='None', zorder=7)
        self._mark_deletable_line(self.toco_pcc_point, group_id)

        self._res_toco = [(D, L, b_stub) for D, L, b_stub, _ in solutions]
        self._res_toco_is_parallel = True
        self.draw_idle()


    def plot_toco_parallel_open(self):
        self.plot_toco_parallel_short(ref_point=(-1.0, 0.0), ref_angle_deg=180.0)


    def plot_toco_series_short(self, ref_point=(-1.0, 0.0), ref_angle_deg=180.0):
        if self.last_gamma is None:
            return

        group_id = self._new_delete_group_id('toco_series')
        group_id = self.plot_norm_impedance_circle(r_norm=1.0, group_id=group_id)

        r_swr = abs(self.last_gamma)
        r_norm = 1.0
        d = r_norm / (r_norm + 1.0)
        r_imp = 1.0 / (r_norm + 1.0)

        # sem intersecao
        if r_swr > (r_imp + d) or r_swr < abs(r_imp - d) or r_swr <= 0:
            return

        # intersecao entre circulos: centro (0,0) e (d,0)
        a = (r_swr * r_swr - r_imp * r_imp + d * d) / (2.0 * d)
        h_sq = r_swr * r_swr - a * a
        if h_sq < 0:
            h_sq = 0
        h = np.sqrt(h_sq)

        points = [complex(a, h), complex(a, -h)]
        if abs(h) < 1e-12:
            points = [complex(a, 0.0)]

        # limpar pontos/labels anteriores
        for p in self.toco_points:
            try:
                p.remove()
            except Exception:
                pass
        self.toco_points = []

        for t in self.toco_labels:
            try:
                t.remove()
            except Exception:
                pass
        self.toco_labels = []

        for ln in self.toco_ab_lines:
            try:
                ln.remove()
            except Exception:
                pass
        self.toco_ab_lines = []

        # plotar pontos A e B
        for idx, g in enumerate(points):
            label = "A" if idx == 0 else "B"
            pt, = self.ax.plot(np.real(g), np.imag(g), 'o', color='orange', markersize=7, zorder=7)
            self.toco_points.append(pt)
            self._mark_deletable_line(pt, group_id)
            ln, = self.ax.plot([0.0, np.real(g)], [0.0, np.imag(g)], color='orange', linestyle='--', linewidth=1.0, zorder=6)
            self.toco_ab_lines.append(ln)
            self._mark_deletable_line(ln, group_id)
            txt = self.ax.text(np.real(g) + 0.02, np.imag(g) + 0.02, label, color='orange', fontsize=8, zorder=7)
            self.toco_labels.append(txt)

        # calcular D e Lₜ por solução (A e B), pareando corretamente
        def _cw_diff(a_from, a_to):
            return (a_from - a_to) % 360.0

        z_gamma = self.last_gamma
        ang_origin = (np.degrees(np.angle(z_gamma)) + 360.0) % 360.0

        # limpar marcadores anteriores de z_s
        for p in self.toco_ys_points:
            try:
                p.remove()
            except Exception:
                pass
        self.toco_ys_points = []

        for ln in self.toco_ys_lines:
            try:
                ln.remove()
            except Exception:
                pass
        self.toco_ys_lines = []

        solutions = []
        for gamma_pt in points:
            z_pt = (1.0 + gamma_pt) / (1.0 - gamma_pt)   # impedância no ponto
            x_stub = -np.imag(z_pt)                        # reatância do toco (oposta)
            gamma_stub = (1j * x_stub - 1.0) / (1j * x_stub + 1.0)

            ang_pt = (np.degrees(np.angle(gamma_pt)) + 360.0) % 360.0
            D = _cw_diff(ang_origin, ang_pt) / 720.0

            ang_stub = (np.degrees(np.angle(gamma_stub)) + 360.0) % 360.0
            L = _cw_diff(ref_angle_deg, ang_stub) / 720.0

            solutions.append((D, L, x_stub, gamma_stub))

        for *_, gamma_stub in solutions:
            pt, = self.ax.plot(np.real(gamma_stub), np.imag(gamma_stub),
                               marker='x', color='cyan', markersize=8, linestyle='None', zorder=7)
            self.toco_ys_points.append(pt)
            self._mark_deletable_line(pt, group_id)
            ln, = self.ax.plot([0.0, np.real(gamma_stub)], [0.0, np.imag(gamma_stub)],
                               color='cyan', linestyle='--', linewidth=1.0, zorder=6)
            self.toco_ys_lines.append(ln)
            self._mark_deletable_line(ln, group_id)

        # plotar ponto de referencia (extremo esquerdo para curto, direito para aberto)
        if getattr(self, 'toco_pcc_point', None) is not None:
            try:
                self.toco_pcc_point.remove()
            except Exception:
                pass
            self.toco_pcc_point = None
        self.toco_pcc_point, = self.ax.plot(ref_point[0], ref_point[1], marker='x', color='orange', markersize=8, linestyle='None', zorder=7)
        self._mark_deletable_line(self.toco_pcc_point, group_id)

        self._res_toco = [(D, L, x_stub) for D, L, x_stub, _ in solutions]
        self._res_toco_is_parallel = False
        self.draw_idle()


    def plot_toco_series_open(self):
        self.plot_toco_series_short(ref_point=(1.0, 0.0), ref_angle_deg=0.0)


    def _clear_double_stub(self):
        for attr in ('ds_stub1_circle', 'ds_stub2_circle', 'ds_yL_point',
                     'ds_gL_circle', 'ds_p1_point', 'ds_p2_point',
                     'ds_swr1_circle', 'ds_swr2_circle', 'ds_p1_prime', 'ds_p2_prime',
                     'ds_forbidden_region'):
            obj = getattr(self, attr, None)
            if obj is not None:
                try:
                    obj.remove()
                except Exception:
                    pass
                setattr(self, attr, None)
        self._ds_intersect_gamma = []
        for t in getattr(self, 'ds_texts', []):
            try:
                t.remove()
            except Exception:
                pass
        self.ds_texts = []
        for lbl in getattr(self, 'ds_p_labels', []):
            try:
                lbl.remove()
            except Exception:
                pass
        self.ds_p_labels = []
        for lbl in getattr(self, 'ds_p_prime_labels', []):
            try:
                lbl.remove()
            except Exception:
                pass
        self.ds_p_prime_labels = []
        for obj in getattr(self, 'ds_gL_arrows', []):
            try: obj.remove()
            except Exception: pass
        self.ds_gL_arrows = []
        for obj in getattr(self, 'ds_swr_arrows', []):
            try: obj.remove()
            except Exception: pass
        self.ds_swr_arrows = []
        for obj in getattr(self, 'ds_stub_points', []):
            try: obj.remove()
            except Exception: pass
        self.ds_stub_points = []
        for obj in getattr(self, 'ds_stub_lines', []):
            try: obj.remove()
            except Exception: pass
        self.ds_stub_lines = []
        for obj in getattr(self, 'ds_stub_text_labels', []):
            try: obj.remove()
            except Exception: pass
        self.ds_stub_text_labels = []
        if getattr(self, 'ds_step1_image', None) is not None:
            try:
                self.ds_step1_image.remove()
            except Exception:
                pass
            self.ds_step1_image = None


    def plot_double_stub_step(self, step, yL_norm, d_lambda):
        self._clear_double_stub()
        if step < 1:
            self.draw_idle()
            return
        self._ds_step1(yL_norm, d_lambda)
        if step >= 2:
            self._ds_step2(yL_norm, d_lambda)
        if step >= 3:
            self._ds_step3(d_lambda)
        if step >= 4:
            self._ds_step4(yL_norm)
        self.draw_idle()


    def _add_circle_direction_arrows(self, cx, cy, r, color, clockwise, count=4):
        """Desenha setas tangentes ao círculo (cx,cy,r) indicando o sentido do percurso."""
        arrows = []
        sign = -1.0 if clockwise else 1.0
        for arrow_t in np.linspace(0, 2 * np.pi, count, endpoint=False) + (np.pi / 4):
            ax_ = cx + r * np.cos(arrow_t)
            ay_ = cy + r * np.sin(arrow_t)
            tangent = sign * np.array([-np.sin(arrow_t), np.cos(arrow_t)])
            tangent = tangent / np.linalg.norm(tangent)
            bx_ = ax_ + tangent[0] * 0.085
            by_ = ay_ + tangent[1] * 0.085
            arrow = self.ax.annotate(
                '', xy=(bx_, by_), xytext=(ax_, ay_),
                arrowprops=dict(
                    arrowstyle='-|>', color=color, lw=2.0,
                    mutation_scale=22,
                ),
                zorder=7,
            )
            arrows.append(arrow)
        return arrows


    def _ds_step1(self, yL_norm, d_lambda):
        # Convenção: admitância y plotada em Γ = (y-1)/(y+1) — mesmo que plot_admittance().
        # Círculo g=1: centro (0.5, 0), raio 0.5 → extremidades no centro e na borda direita.
        # Stub 1: mesmo círculo rotado anti-horário por theta (de stub 2 em direção à carga).
        theta = d_lambda * 4.0 * np.pi
        t = np.linspace(0, 2 * np.pi, 800)

        # Círculo do estube 2: g=1, centro (0.5, 0), raio 0.5
        self.ds_stub2_circle, = self.ax.plot(
            0.5 + 0.5 * np.cos(t), 0.5 * np.sin(t),
            color='red', linestyle='-', linewidth=1.8, zorder=6
        )

        # Círculo do estube 1: centro (0.5, 0) rotado anti-horário por theta
        cx1 = 0.5 * np.cos(theta)
        cy1 = 0.5 * np.sin(theta)
        self.ds_stub1_circle, = self.ax.plot(
            cx1 + 0.5 * np.cos(t), cy1 + 0.5 * np.sin(t),
            color='red', linestyle='-', linewidth=1.8, zorder=6
        )

        # Região proibida: para g acima de um valor crítico, o círculo de
        # condutância constante g deixa de tangenciar/cruzar o círculo do
        # estube 1 (rotado) em dois pontos — não há solução de toco duplo
        # para este espaçamento d. Essa região é o disco (entre o círculo
        # crítico e o ponto Γ=1, no extremo direito da carta) varrido por
        # todos os círculos g > g_crítico.
        cos_t = np.cos(theta)
        r_f = (1.0 - cos_t) / (3.0 - cos_t)
        cx_f = 1.0 - r_f
        g_boundary = None
        if r_f > 1e-6:
            g_boundary = cx_f / (1.0 - cx_f)
            self.ds_forbidden_region = Circle(
                (cx_f, 0.0), r_f,
                facecolor='red', alpha=0.18, hatch='////',
                edgecolor='darkred', linestyle='--', linewidth=1.4,
                zorder=4,
            )
            self.ax.add_patch(self.ds_forbidden_region)

        # Ponto y_L: Γ = (y_L - 1) / (y_L + 1)
        gamma_yL = (yL_norm - 1.0) / (yL_norm + 1.0)
        self.ds_yL_point, = self.ax.plot(
            np.real(gamma_yL), np.imag(gamma_yL),
            'mo', markersize=7, zorder=7
        )

        g = np.real(yL_norm)
        b = np.imag(yL_norm)
        rot_deg = np.degrees(theta)

        forbidden_note = ""
        if g_boundary is not None:
            forbidden_note = f"\nRegião proibida (rachurada): g > {g_boundary:.4f}"
            if g > g_boundary:
                forbidden_note += "\n⚠ Yₗ está na região proibida — sem solução de toco duplo para este d!"

        self._ds_step_text = (
            f"[Passo 1]\n"
            f"Yₗ = {g:.4f} {'+' if b >= 0 else '-'} j{abs(b):.4f}\n"
            f"d = {d_lambda:.4f}λ  (rotação = {rot_deg:.2f}°)\n"
            f"Estube 2: Círculo SWR constante de resistência unitária\n"
            f"Estube 1: Círculo rotado {rot_deg:.1f}° anti-horário"
            f"{forbidden_note}"
        )


    def _ds_step2(self, yL_norm, d_lambda):
        theta = d_lambda * 4.0 * np.pi
        gL = np.real(yL_norm)

        # Círculo de condutância constante g=gL: centro (gL/(gL+1), 0), raio 1/(gL+1)
        if gL <= -1:
            return
        cg_cx = gL / (gL + 1.0)
        cg_r  = 1.0 / abs(gL + 1.0)

        t = np.linspace(0, 2 * np.pi, 800)
        self.ds_gL_circle, = self.ax.plot(
            cg_cx + cg_r * np.cos(t), cg_r * np.sin(t),
            color='blue', linestyle='--', linewidth=1.8, zorder=6
        )

        # Setas ao longo do círculo indicando o sentido anti-horário do percurso
        # (parametrização com t crescente já é anti-horária).
        self.ds_gL_arrows.extend(
            self._add_circle_direction_arrows(cg_cx, 0.0, cg_r, 'blue', clockwise=False)
        )

        # Círculo do estube 1: centro (0.5*cos θ, 0.5*sin θ), raio 0.5
        s1_cx = 0.5 * np.cos(theta)
        s1_cy = 0.5 * np.sin(theta)
        s1_r  = 0.5

        # Interseção geométrica de dois círculos
        dx = s1_cx - cg_cx
        dy = s1_cy - 0.0
        d  = np.sqrt(dx**2 + dy**2)

        no_solution = (d == 0) or (d > cg_r + s1_r + 1e-9) or (d < abs(cg_r - s1_r) - 1e-9)

        if no_solution:
            self._ds_step_text = (
                f"[Passo 2]\n"
                f"Sem solução: g={gL:.4f} não intercepta o círculo do estube 1.\n"
                f"Ajuste d ou a carga."
            )
            return

        a   = (cg_r**2 - s1_r**2 + d**2) / (2.0 * d)
        h2  = cg_r**2 - a**2
        h   = np.sqrt(max(h2, 0.0))

        # ponto médio
        mx = cg_cx + a * dx / d
        my =  0.0  + a * dy / d

        # direção perpendicular
        px = -dy / d
        py =  dx / d

        pts_gamma = [
            complex(mx + h * px, my + h * py),
            complex(mx - h * px, my - h * py),
        ]
        self._ds_intersect_gamma = pts_gamma  # cache para passo 3

        y_pts = [(1.0 + g) / (1.0 - g) for g in pts_gamma]

        point_attrs = ('ds_p1_point', 'ds_p2_point')
        labels_txt  = ('P1', 'P2')

        for i, gamma_pt in enumerate(pts_gamma):
            pt, = self.ax.plot(
                np.real(gamma_pt), np.imag(gamma_pt),
                'o', color='blue', markersize=7, zorder=8
            )
            setattr(self, point_attrs[i], pt)
            lbl = self.ax.text(
                np.real(gamma_pt) + 0.04, np.imag(gamma_pt) + 0.04,
                labels_txt[i], color='blue', fontsize=8, zorder=9, backgroundcolor='yellow',
            )
            self.ds_p_labels.append(lbl)

        b1 = np.imag(y_pts[0])
        b2 = np.imag(y_pts[1])
        bs1_A = b1 - np.imag(yL_norm)
        bs1_B = b2 - np.imag(yL_norm)

        self._ds_step_text = (
            f"[Passo 2]\n"
            f"Azul: círculo g={gL:.4f} (condutância constante de yₗ, "
            f"percorrido no sentido anti-horário)\n"
            f"Cálculo: Yₛ₁ = P1 - Yₗ  ou  Yₛ₁ = P2 - Yₗ\n"
            f"P1={np.real(y_pts[0]):.4f}{'+' if b1>=0 else ''}{b1:.4f}j  →  Yₛ₁ = j{bs1_A:+.4f}\n"
            f"P2={np.real(y_pts[1]):.4f}{'+' if b2>=0 else ''}{b2:.4f}j  →  Yₛ₁ = j{bs1_B:+.4f}"
        )


    def _ds_step3(self, d_lambda):
        pts_gamma = getattr(self, '_ds_intersect_gamma', [])
        if not pts_gamma:
            return

        theta = d_lambda * 4.0 * np.pi
        t = np.linspace(0, 2 * np.pi, 800)

        swr_attrs   = ('ds_swr1_circle', 'ds_swr2_circle')
        prime_attrs = ('ds_p1_prime',    'ds_p2_prime')
        prime_lbl   = ("P1'",            "P2'")
        swr_colors  = ('darkorange',     'darkviolet')

        y_primes = []
        prime_gammas = []

        for i, gamma_p in enumerate(pts_gamma):
            r = abs(gamma_p)

            # Circunferência SWR centrada na origem passando por P
            circ, = self.ax.plot(
                r * np.cos(t), r * np.sin(t),
                color=swr_colors[i], linestyle='--', linewidth=2.0, zorder=5
            )
            setattr(self, swr_attrs[i], circ)

            # Setas indicando o sentido horário do percurso (P → P', rotação
            # horária por theta).
            self.ds_swr_arrows.extend(
                self._add_circle_direction_arrows(0.0, 0.0, r, swr_colors[i], clockwise=True)
            )

            # Rotação horária por theta: P' = P * e^(-j*theta)
            gamma_prime = gamma_p * np.exp(-1j * theta)
            prime_gammas.append(gamma_prime)
            y_prime = (1.0 + gamma_prime) / (1.0 - gamma_prime)
            y_primes.append(y_prime)

            # Plota P'
            pt, = self.ax.plot(
                np.real(gamma_prime), np.imag(gamma_prime),
                'o', color='limegreen', markersize=7, zorder=8
            )
            setattr(self, prime_attrs[i], pt)

            lbl = self.ax.text(
                np.real(gamma_prime) + 0.04, np.imag(gamma_prime) + 0.04,
                prime_lbl[i], color='limegreen', fontsize=8, zorder=9, backgroundcolor='yellow',
            )
            self.ds_p_prime_labels.append(lbl)

        self._ds_prime_gamma = prime_gammas  # cache para passo 4

        # Y_s2 = O - y(P') onde O = 1+j0
        lines = [
            "[Passo 3]",
            "Cálculo: Yₛ₂ = O - P1'  ou  Yₛ₂ = O - P2'  (O = 1+j0)",
        ]
        for i, yp in enumerate(y_primes):
            ys2 = 1.0 - yp
            br = np.real(yp)
            bi = np.imag(yp)
            bs2 = np.imag(ys2)
            lbl_p = prime_lbl[i]
            lines.append(
                f"{lbl_p}={br:.4f}{'+' if bi>=0 else ''}{bi:.4f}j  "
                f"→  Yₛ₂ = j{bs2:+.4f}"
            )

        self._ds_step_text = "\n".join(lines)


    def _ds_step4(self, yL_norm):
        pts_gamma   = getattr(self, '_ds_intersect_gamma', [])
        prime_gamma = getattr(self, '_ds_prime_gamma', [])
        if not pts_gamma or not prime_gamma:
            return

        # Admitâncias nos pontos P1, P2 e P1', P2'
        y_pts    = [(1.0 + g) / (1.0 - g) for g in pts_gamma]
        y_primes = [(1.0 + g) / (1.0 - g) for g in prime_gamma]

        # Susceptâncias dos estubes (valores puros imaginários)
        # Y_s1 = y(P) - y_L  →  b_s1 = Im(y(P)) - Im(y_L)
        bs1 = [np.imag(yp) - np.imag(yL_norm) for yp in y_pts]
        # Y_s2 = 1 - y(P')   →  b_s2 = -Im(y(P'))
        bs2 = [-np.imag(yp) for yp in y_primes]

        def ys_gamma(b):
            """Γ de admitância pura imaginária y = jb."""
            y = 1j * b
            return (y - 1.0) / (y + 1.0)

        def stub_length(b):
            """Comprimento do toco em curto-circuito para susceptância b (em λ)."""
            phi = np.angle(ys_gamma(b))
            return ((-phi) % (2.0 * np.pi)) / (4.0 * np.pi)

        # Cores distintas de todas as já usadas no toco duplo:
        # (limegreen, darkorange/orange, deepskyblue, magenta, darkviolet já usadas)
        colors = {
            'Yₛ₁(A)': 'red',
            'Yₛ₁(B)': 'royalblue',
            'Yₛ₂(A)': 'hotpink',
            'Yₛ₂(B)': 'teal',
        }

        points_data = [
            (bs1[0], 'Yₛ₁(A)'),
            (bs1[1], 'Yₛ₁(B)'),
            (bs2[0], 'Yₛ₂(A)'),
            (bs2[1], 'Yₛ₂(B)'),
        ]

        for b_val, lbl in points_data:
            col  = colors[lbl]
            gam  = ys_gamma(b_val)
            rx, ry = np.real(gam), np.imag(gam)

            # Reta do centro da carta ao ponto
            ln, = self.ax.plot([0.0, rx], [0.0, ry],
                               color=col, linestyle='-', linewidth=1.5, zorder=6)
            self.ds_stub_lines.append(ln)

            # Ponto na borda da carta
            pt, = self.ax.plot(rx, ry, 'o', color=col, markersize=7, zorder=8)
            self.ds_stub_points.append(pt)

            # Rótulo próximo ao ponto
            lbl_txt = self.ax.text(rx + 0.04, ry + 0.04, lbl,
                                   color=col, fontsize=8, zorder=9, backgroundcolor='yellow'),
            self.ds_stub_text_labels.append(lbl_txt)

        ls1_A = stub_length(bs1[0])
        ls1_B = stub_length(bs1[1])
        ls2_A = stub_length(bs2[0])
        ls2_B = stub_length(bs2[1])

        self._ds_step_text = (
            f"[Passo 4]\n"
            f"Solução A:  Lₛ₁ = {ls1_A:.4f}λ   Lₛ₂ = {ls2_A:.4f}λ\n"
            f"            Yₛ₁(A) = j{bs1[0]:+.4f}   Yₛ₂(A) = j{bs2[0]:+.4f}\n"
            f"Solução B:  Lₛ₁ = {ls1_B:.4f}λ   Lₛ₂ = {ls2_B:.4f}λ\n"
            f"            Yₛ₁(B) = j{bs1[1]:+.4f}   Yₛ₂(B) = j{bs2[1]:+.4f}"
        )


    def animate_rotation(self, gamma_L):
        radius = abs(gamma_L)
        initial_angle = np.angle(gamma_L)

        # ponto animado
        self.rot_point, = self.ax.plot([], [], 'ro', markersize=6)

        # círculo SWR (estático durante animação)
        theta = np.linspace(0, 2*np.pi, 8000)
        self.ax.plot(radius*np.cos(theta),
                    radius*np.sin(theta),
                    linestyle='--',
                    linewidth=1,
                    color='blue')

        def update(frame):
            theta_rot = initial_angle - frame
            x = radius * np.cos(theta_rot)
            y = radius * np.sin(theta_rot)

            self.rot_point.set_data(x, y)
            return self.rot_point,

        self.ani = FuncAnimation(
            self.fig,
            update,
            frames=np.linspace(0, 2*np.pi, 200),
            interval=20,
            blit=True,
            repeat=False
        )

        self.draw_idle()

    def advance(self):
        # desenha reta azul (contínua até z_c e tracejada até a borda externa) e mostra |Γ|
        gamma = getattr(self, 'last_gamma', None)
        if gamma is None:
            return

        angle = np.angle(gamma)
        x_gamma = np.real(gamma)
        y_gamma = np.imag(gamma)
        x_end = self.r_lambda * np.cos(angle)
        y_end = self.r_lambda * np.sin(angle)

        # remover linhas anteriores se existirem
        if hasattr(self, 'gamma_line') and getattr(self, 'gamma_line') is not None:
            try:
                self.gamma_line.remove()
            except Exception:
                pass
            self.gamma_line = None
        if hasattr(self, 'gamma_line_ext') and getattr(self, 'gamma_line_ext') is not None:
            try:
                self.gamma_line_ext.remove()
            except Exception:
                pass
            self.gamma_line_ext = None

        group_id = self._new_delete_group_id('gamma')

        # segmento contínuo: do centro até a bolinha de z_c
        self.gamma_line, = self.ax.plot([0, x_gamma], [0, y_gamma], color='blue', linestyle='-', linewidth=1.2, zorder=6)
        self._mark_deletable_line(self.gamma_line, group_id)
        # segmento tracejado: da bolinha de z_c até a circunferência externa
        self.gamma_line_ext, = self.ax.plot([x_gamma, x_end], [y_gamma, y_end], color='blue', linestyle='--', linewidth=1.2, zorder=6)
        self._mark_deletable_line(self.gamma_line_ext, group_id)

        # calcular módulo e aplicar multiplicador interno (9.1)
        dist = abs(gamma)
        num = dist * 9.1
        den = 1.0 * 9.1
        result = num / den

        # calcular ângulo via atan2(y,x) (usando coordenadas da bolinha azul)
        xb = np.real(gamma)
        yb = np.imag(gamma)
        ang_deg = np.degrees(np.arctan2(yb, xb))
        # normalizar para [-180, 180)
        ang_deg = ((ang_deg + 180) % 360) - 180

        self._res_gamma = (result, ang_deg)
        self.draw_idle()




class HelpDialog(QDialog):

    TOPICS = [
        ("Manual", "manual.pdf"),
        ("Ferramentas", "ferramentas.pdf"),
        ("Impedância / Admitância", "impedancia_admitancia.pdf"),
        ("Linha de Transmissão", "linha_transmissao.pdf"),
        ("Linha de Transmissão com Perdas", "lt_perdas.pdf"),
        ("Casamento por Toco Simples", "toco_simples.pdf"),
        ("Casamento por Toco Duplo", "toco_duplo.pdf"),
    ]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Ajuda")
        self.resize(950, 680)

        self.topic_list = QListWidget()
        self.topic_list.setFixedWidth(230)
        for label, _ in self.TOPICS:
            self.topic_list.addItem(label)
        self.topic_list.currentRowChanged.connect(self._on_topic_selected)

        self.pdf_doc = QPdfDocument(self)
        self.pdf_doc.statusChanged.connect(self._on_pdf_status_changed)
        self.pdf_view = QPdfView()
        self.pdf_view.setDocument(self.pdf_doc)
        self.pdf_view.setPageMode(QPdfView.PageMode.MultiPage)
        self.pdf_view.setZoomMode(QPdfView.ZoomMode.FitToWidth)
        self.pdf_view.setVisible(False)

        self.placeholder_lbl = QLabel("Selecione um tópico à esquerda.")
        self.placeholder_lbl.setAlignment(Qt.AlignCenter)
        self.placeholder_lbl.setStyleSheet("color:#7a8794; font-size:14px;")

        viewer_container = QWidget()
        viewer_layout = QVBoxLayout(viewer_container)
        viewer_layout.setContentsMargins(0, 0, 0, 0)
        viewer_layout.addWidget(self.placeholder_lbl)
        viewer_layout.addWidget(self.pdf_view)

        layout = QHBoxLayout(self)
        layout.addWidget(self.topic_list)
        layout.addWidget(viewer_container, 1)

    def _on_topic_selected(self, row):
        if row < 0 or row >= len(self.TOPICS):
            return
        _, filename = self.TOPICS[row]
        path = os.path.join(_base_dir(), "manual", filename)
        if not os.path.exists(path):
            self.pdf_view.setVisible(False)
            self.placeholder_lbl.setText(f"Documento ainda não disponível:\n{filename}")
            self.placeholder_lbl.setVisible(True)
            return
        self.pdf_doc.load(path)
        self.placeholder_lbl.setVisible(False)
        self.pdf_view.setVisible(True)

    def _on_pdf_status_changed(self, status):
        # Garante que cada tópico sempre abra na própria primeira página,
        # em vez de manter a posição de rolagem deixada pelo tópico anterior.
        if status == QPdfDocument.Status.Ready:
            nav = self.pdf_view.pageNavigator()
            if nav is not None:
                nav.jump(0, QPointF(0, 0))


class MainWindow(QWidget):

    def __init__(self):
        super().__init__()
        self.setWindowTitle("SmithPy")
        app_icon = load_app_icon()
        if app_icon is not None:
            self.setWindowIcon(app_icon)

        # ── Widgets ───────────────────────────────────────────────
        self.z0_input = QLineEdit("100")
        self.rl_input = QLineEdit("40")
        self.xl_input = QLineEdit("30")
        for w in (self.z0_input, self.rl_input, self.xl_input):
            w.setFixedWidth(65)

        self.u_input = QLineEdit("0.6")
        self.l_input = QLineEdit("30")
        self.f_input = QLineEdit("2000")
        for w in (self.u_input, self.l_input, self.f_input):
            w.setFixedWidth(58)

        self.lambda_button = QPushButton("ℓ/λ")
        self.lambda_button.clicked.connect(self.calculate_lambda)
        self.lambda_button.setFixedWidth(80)

        self.plot_button = QPushButton("Zc")
        self.plot_button.clicked.connect(self.plot)
        self.plot_button.setFixedWidth(55)

        self.swr_button = QPushButton("SWR")
        self.swr_button.clicked.connect(self.swr)
        self.swr_button.setFixedWidth(70)

        self.coord_label = QLabel("z = —")
        self.coord_label.setStyleSheet("font-weight:600; font-size:13px;")
        self.coord_label.setToolTip("Impedância normalizada no ponto onde o mouse está sobre a carta")

        self.advance_button = QPushButton("Γ")
        self.advance_button.clicked.connect(self.advance)
        self.advance_button.setFixedWidth(50)

        self.yc_button = QPushButton("Yc")
        self.yc_button.clicked.connect(self.yc)
        self.yc_button.setFixedWidth(55)

        self.l_lambda_input = QLineEdit("0.6")
        self.l_lambda_input.setFixedWidth(62)

        self.z_ent_button = QPushButton("Zent")
        self.z_ent_button.clicked.connect(self.z_ent)
        self.z_ent_button.setFixedWidth(70)

        self.vm_button = QPushButton("Vmáx/Vmín")
        self.vm_button.clicked.connect(self.vmax_vmin)
        self.vm_button.setFixedWidth(100)

        self.vertical_button = QPushButton("Parâmetros")
        self.vertical_button.setCheckable(True)
        self.vertical_button.setFixedWidth(90)
        self.vertical_button.clicked.connect(self.toggle_vertical_tool)

        self.reta_lbl_gamma_mag  = QLabel("—")
        self.reta_lbl_gamma_ang  = QLabel("—")
        self.reta_lbl_swr        = QLabel("—")
        self.reta_lbl_dbs        = QLabel("—")
        self.reta_lbl_rl         = QLabel("—")
        self.reta_lbl_atten      = QLabel("—")
        self.reta_lbl_swr_loss   = QLabel("—")
        self.reta_lbl_rfl_loss   = QLabel("—")
        self.reta_lbl_sw_peak    = QLabel("—")
        self.reta_lbl_pwr_refl   = QLabel("—")
        self.reta_lbl_transm_p   = QLabel("—")
        self.reta_lbl_transm_ei  = QLabel("—")

        self.erase_button = QPushButton("X")
        self.erase_button.setObjectName("iconToolButton")
        self.erase_button.setCheckable(True)
        self.erase_button.setFixedSize(34, 34)
        self.erase_button.clicked.connect(self.toggle_erase_tool)

        self.toco_combo_mode = QComboBox()
        self.toco_combo_mode.addItems(["Em Série", "Em Paralelo"])
        self.toco_combo_mode.setFixedWidth(110)

        self.toco_combo_term = QComboBox()
        self.toco_combo_term.addItems(["Curto-Circuito", "Aberto"])
        self.toco_combo_term.setFixedWidth(130)

        self.btn_casar_toco = QPushButton("Casar Toco")
        self.btn_casar_toco.clicked.connect(self.casar_toco)
        self.btn_casar_toco.setFixedWidth(90)

        self.zoom_label = QLabel("Zoom: 100%")
        self.zoom_slider = QSlider(Qt.Horizontal)
        self.zoom_slider.setRange(100, 1000)
        self.zoom_slider.setValue(150)
        self.zoom_slider.setFixedWidth(145)
        self.zoom_slider.valueChanged.connect(self.on_zoom_changed)

        self.loss_z_input = QLineEdit("1.0")
        self.loss_alpha_input = QLineEdit("0.02")
        self.loss_beta_input = QLineEdit("1.0")
        for w in (self.loss_z_input, self.loss_alpha_input, self.loss_beta_input):
            w.setFixedWidth(55)

        self.loss_gamma_button = QPushButton("Γ(z) perdas")
        self.loss_gamma_button.clicked.connect(self.plot_lossy_gamma)
        self.loss_gamma_button.setFixedWidth(105)

        self.ds_y0_input = QLineEdit("50")
        self.ds_gL_input = QLineEdit("40")
        self.ds_bL_input = QLineEdit("25")
        self.ds_d_input  = QLineEdit("0.4")
        for w in (self.ds_y0_input, self.ds_gL_input, self.ds_bL_input, self.ds_d_input):
            w.setFixedWidth(58)

        self.ds_step_label = QLabel("Passo: —")

        self.ds_back_btn = QPushButton("◀ Voltar")
        self.ds_back_btn.setFixedWidth(88)
        self.ds_back_btn.clicked.connect(self.ds_back)

        self.ds_adv_btn = QPushButton("Avançar ▶")
        self.ds_adv_btn.setFixedWidth(98)
        self.ds_adv_btn.clicked.connect(self.ds_advance)

        self.ds_step = 0

        # ── Tooltips ──────────────────────────────────────────────
        self.z0_input.setToolTip("Impedância característica da linha Z₀ (Ω)")
        self.rl_input.setToolTip("Parte real da impedância de carga R<sub>L</sub> (Ω)")
        self.xl_input.setToolTip("Parte imaginária da impedância de carga X<sub>L</sub> (Ω)")
        self.plot_button.setToolTip("Plota a impedância normalizada zc = Z<sub>L</sub> / Z₀ na carta")
        self.yc_button.setToolTip("Plota a admitância normalizada yc = 1 / zc (ponto oposto)")
        self.advance_button.setToolTip("Calcula e plota o coeficiente de reflexão Γ")
        self.swr_button.setToolTip("Plota a circunferência de SWR (Razão de Onda Estacionária)")
        self.u_input.setToolTip("Velocidade de propagação relativa (0 a 1), onde 1 = c = 3×10⁸ m/s")
        self.l_input.setToolTip("Comprimento físico da linha de transmissão (m)")
        self.f_input.setToolTip("Frequência de operação (kHz)")
        self.lambda_button.setToolTip("Calcula o deslocamento em comprimentos de onda (ℓ/λ)")
        self.l_lambda_input.setToolTip("Comprimento da linha normalizado em λ (comprimentos de onda)")
        self.z_ent_button.setToolTip("Calcula e plota a impedância de entrada Zent para ℓ/λ dado")
        self.vm_button.setToolTip("Localiza as posições de Vmáx e Vmín ao longo da linha")
        self.vertical_button.setToolTip("Ativa ferramenta de reta vertical (90°)\nClique e arraste na carta para posicionar")
        self.erase_button.setToolTip("Ativa modo apagar — clique sobre uma linha na carta para removê-la")
        self.zoom_slider.setToolTip("Ajusta o nível de zoom da carta de Smith")
        self.toco_combo_mode.setToolTip("Tipo de conexão do toco (série ou paralelo)")
        self.toco_combo_term.setToolTip("Terminação do toco (curto-circuito ou circuito aberto)")
        self.btn_casar_toco.setToolTip("Calcula e plota o casamento de impedância por toco simples")
        self.loss_z_input.setToolTip("Comprimento da seção de linha com perdas (m)")
        self.loss_alpha_input.setToolTip("Constante de atenuação α (Np/m)")
        self.loss_beta_input.setToolTip("Constante de fase β (rad/m)")
        self.loss_gamma_button.setToolTip("Plota Γ(z) com perdas ao longo da linha — a espiral de atenuação")
        self.ds_y0_input.setToolTip("Admitância característica da linha Y₀ (S)")
        self.ds_gL_input.setToolTip("Parte real da admitância de carga G<sub>L</sub> (S)")
        self.ds_bL_input.setToolTip("Parte imaginária da admitância de carga B<sub>L</sub> (S)")
        self.ds_d_input.setToolTip("Distância entre os dois tocos d (em λ)")
        self.ds_back_btn.setToolTip("Volta ao passo anterior do procedimento de toco duplo")
        self.ds_adv_btn.setToolTip("Avança para o próximo passo do procedimento de toco duplo")

        # ── Canvas & Toolbar ──────────────────────────────────────
        self.canvas = SmithChartCanvas()
        self.canvas.coord_callback = self.coord_label.setText
        self.toolbar = NavigationToolbar(self.canvas, self)
        self.toolbar.setObjectName("mplToolbar")

        self.angle_button = QPushButton("∠")
        self.angle_button.setObjectName("iconToolButton")
        self.angle_button.setCheckable(True)
        self.angle_button.setFixedSize(34, 34)
        self.angle_button.setToolTip(
            "Mostra duas retas a partir da origem (arraste-as para girar) "
            "e o ângulo/comprimento entre elas"
        )
        self.angle_button.clicked.connect(self.toggle_angle_tool)

        self.angle_dir_button = QPushButton("Sentido: Gerador")
        self.angle_dir_button.setCheckable(True)
        self.angle_dir_button.setToolTip(
            "Gerador = sentido horário (Referência → Alvo, em direção ao gerador)\n"
            "Carga = sentido anti-horário (Referência → Alvo, em direção à carga)"
        )
        self.angle_dir_button.clicked.connect(self.toggle_angle_direction)

        self.help_button = QPushButton("?")
        self.help_button.setObjectName("iconToolButton")
        self.help_button.setFixedSize(34, 34)
        self.help_button.setToolTip("Abre o manual do usuário por tópico")
        self.help_button.clicked.connect(self.open_help_dialog)

        self.fullscreen_button = QPushButton("⛶")
        self.fullscreen_button.setObjectName("iconToolButton")
        self.fullscreen_button.setCheckable(True)
        self.fullscreen_button.setFixedSize(34, 34)
        self.fullscreen_button.setToolTip("Alterna o programa para tela cheia")
        self.fullscreen_button.clicked.connect(self.toggle_fullscreen)

        # ── Helpers de layout ─────────────────────────────────────
        def _hrow():
            r = QHBoxLayout()
            r.setContentsMargins(0, 0, 0, 0)
            r.setSpacing(0)
            r.setAlignment(Qt.AlignLeft)
            return r

        def _group(title, *rows):
            box = QGroupBox(title)
            lay = QVBoxLayout()
            lay.setContentsMargins(4, 2, 4, 4)
            lay.setSpacing(3)
            for row in rows:
                lay.addLayout(row)
            box.setLayout(lay)
            return box

        def _li(label_text, input_widget):
            """Envolve label+input num único QFrame com borda, como um campo só."""
            frame = QFrame()
            frame.setObjectName("inputPair")
            row = QHBoxLayout(frame)
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(0)
            lbl = QLabel(label_text)
            lbl.setObjectName("inputPairLabel")
            row.addWidget(lbl)
            row.addWidget(input_widget)
            return frame

        # ── Linhas de controle ────────────────────────────────────
        r_z = _hrow()
        r_z.addWidget(_li("Z₀:", self.z0_input))
        r_z.addSpacing(3)
        r_z.addWidget(_li("<html>R<sub>L</sub>:</html>", self.rl_input))
        r_z.addSpacing(3)
        r_z.addWidget(_li("<html>X<sub>L</sub>:</html>", self.xl_input))

        r_action = _hrow()
        r_action.addWidget(self.plot_button)
        r_action.addSpacing(2)
        r_action.addWidget(self.yc_button)
        r_action.addSpacing(2)
        r_action.addWidget(self.advance_button)
        r_action.addSpacing(2)
        r_action.addWidget(self.swr_button)
        r_action.addSpacing(8)
        r_action.addWidget(self.coord_label)
        r_action.addStretch()

        r_lambda = _hrow()
        r_lambda.addWidget(_li("u:", self.u_input))
        r_lambda.addSpacing(3)
        r_lambda.addWidget(_li("ℓ (m):", self.l_input))
        r_lambda.addSpacing(3)
        r_lambda.addWidget(_li("f (kHz):", self.f_input))
        r_lambda.addSpacing(3)
        r_lambda.addWidget(self.lambda_button)

        r_tools = _hrow()
        r_tools.addWidget(_li("ℓ/λ:", self.l_lambda_input))
        r_tools.addSpacing(3)
        r_tools.addWidget(self.z_ent_button)
        r_tools.addSpacing(2)
        r_tools.addWidget(self.vm_button)

        r_draw = _hrow()
        r_draw.addWidget(self.vertical_button)
        r_draw.addSpacing(6)
        r_draw.addWidget(self.zoom_label)
        r_draw.addSpacing(2)
        r_draw.addWidget(self.zoom_slider)

        r_toco = _hrow()
        r_toco.addWidget(self.toco_combo_mode)
        r_toco.addSpacing(2)
        r_toco.addWidget(self.toco_combo_term)
        r_toco.addSpacing(2)
        r_toco.addWidget(self.btn_casar_toco)

        r_perdas = _hrow()
        r_perdas.addWidget(_li("z:", self.loss_z_input))
        r_perdas.addSpacing(3)
        r_perdas.addWidget(_li("α:", self.loss_alpha_input))
        r_perdas.addSpacing(3)
        r_perdas.addWidget(_li("β:", self.loss_beta_input))
        r_perdas.addSpacing(3)
        r_perdas.addWidget(self.loss_gamma_button)

        r_ds_in = _hrow()
        r_ds_in.addWidget(_li("Y₀:", self.ds_y0_input))
        r_ds_in.addSpacing(3)
        r_ds_in.addWidget(_li("<html>G<sub>L</sub>:</html>", self.ds_gL_input))
        r_ds_in.addSpacing(3)
        r_ds_in.addWidget(_li("<html>B<sub>L</sub>:</html>", self.ds_bL_input))
        r_ds_in.addSpacing(3)
        r_ds_in.addWidget(_li("d(λ):", self.ds_d_input))

        r_ds_ctrl = _hrow()
        r_ds_ctrl.addWidget(self.ds_step_label)
        r_ds_ctrl.addSpacing(4)
        r_ds_ctrl.addWidget(self.ds_back_btn)
        r_ds_ctrl.addSpacing(2)
        r_ds_ctrl.addWidget(self.ds_adv_btn)

        # ── Grupos (QGroupBox) ────────────────────────────────────
        grp_imp  = _group("Impedância", r_z, r_action)
        grp_line = _group("Linha de Transmissão", r_lambda, r_tools, r_draw)
        grp_toco = _group("Toco Simples", r_toco)
        grp_loss = _group("Coeficiente de Reflexão - LT com Perdas", r_perdas)
        grp_ds   = _group("Toco Duplo - Curto-Circuito/Paralelo", r_ds_in, r_ds_ctrl)

        # ── Grupos de resultados (inicialmente ocultos) ───────────
        def _res_row(label_text, value_lbl):
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(4)
            lbl = QLabel(label_text)
            lbl.setStyleSheet("color:#5a6a7a; font-size:11px;")
            value_lbl.setStyleSheet("font-weight:600; font-size:11px;")
            row.addWidget(lbl)
            row.addStretch()
            row.addWidget(value_lbl)
            return row

        def _res_block(value_lbl):
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            value_lbl.setStyleSheet("font-size:11px; font-family:monospace;")
            value_lbl.setWordWrap(True)
            row.addWidget(value_lbl)
            return row

        def _res_group(title, *rows):
            box = QGroupBox(title)
            box.setStyleSheet("QGroupBox { font-weight:bold; }")
            lay = QVBoxLayout()
            lay.setContentsMargins(8, 4, 8, 6)
            lay.setSpacing(3)
            for r in rows:
                lay.addLayout(r)
            box.setLayout(lay)
            box.setVisible(False)
            return box

        # Impedância / Admitância
        self.res_zc = QLabel("—")
        self.res_yc = QLabel("—")
        self.grp_res_imp = _res_group(
            "Impedância / Admitância (Normalizadas)",
            _res_row("Zc =", self.res_zc),
            _res_row("Yc =", self.res_yc),
        )

        # Coeficiente de Reflexão
        self.res_gamma_mag = QLabel("—")
        self.res_gamma_ang = QLabel("—")
        self.res_lt_swr    = QLabel("—")
        self.grp_res_gamma = _res_group(
            "Coeficiente de Reflexão",
            _res_row("|Γ| =", self.res_gamma_mag),
            _res_row("∠Γ =",  self.res_gamma_ang),
            _res_row("SWR =", self.res_lt_swr),
        )

        # Linha de Transmissão
        self.res_lt_lambda  = QLabel("—")
        self.res_lt_llambda = QLabel("—")
        self.res_lt_graus   = QLabel("—")
        self.res_lt_rot     = QLabel("—")
        self.res_lt_inicio  = QLabel("—")
        self.res_lt_vmax    = QLabel("—")
        self.res_lt_vmin    = QLabel("—")
        self.grp_res_lt = _res_group(
            "Linha de Transmissão",
            _res_row("λ =",            self.res_lt_lambda),
            _res_row("ℓ/λ =",          self.res_lt_llambda),
            _res_row("ℓ (°) =",        self.res_lt_graus),
            _res_row("Rotação total =", self.res_lt_rot),
            _res_row("Início ∠Γ =",    self.res_lt_inicio),
            _res_row("Vmáx",           self.res_lt_vmax),
            _res_row("Vmín",           self.res_lt_vmin),
        )

        # Γ(z) com Perdas
        self.res_lossy_lbl = QLabel("—")
        self.grp_res_lossy = _res_group(
            "Γ(z) com Perdas",
            _res_block(self.res_lossy_lbl),
        )

        # Casamento por Toco
        self.res_toco_lbl = QLabel("—")
        self.grp_res_toco = _res_group(
            "Casamento por Toco",
            _res_block(self.res_toco_lbl),
        )

        # Toco Duplo — Resultados
        self.res_ds_lbl = QLabel("—")
        self.grp_res_ds = _res_group(
            "Toco Duplo — Resultados",
            _res_block(self.res_ds_lbl),
        )

        # Ferramenta de ângulo entre duas retas
        row_angle_dir = QHBoxLayout()
        row_angle_dir.setContentsMargins(0, 0, 0, 0)
        row_angle_dir.addWidget(self.angle_dir_button)
        row_angle_dir.addStretch()

        self.res_angulo_deg = QLabel("—")
        self.res_angulo_len = QLabel("—")
        self.grp_res_angulo = _res_group(
            "Ângulo entre Retas",
            row_angle_dir,
            _res_row("∠ (Referência → Alvo) =", self.res_angulo_deg),
            _res_row("Comprimento (ℓ/λ) =",      self.res_angulo_len),
        )
        self.grp_res_angulo.setVisible(False)
        self.canvas.angle_result_callback = self._update_angle_labels

        # ── Painel esquerdo com scroll ────────────────────────────
        controls_widget = QWidget()
        controls_layout = QVBoxLayout(controls_widget)
        controls_layout.setContentsMargins(0, 0, 0, 0)
        controls_layout.setSpacing(4)

        top_buttons_row = QHBoxLayout()
        top_buttons_row.setContentsMargins(0, 0, 0, 0)
        top_buttons_row.setSpacing(4)
        top_buttons_row.addWidget(self.angle_button)
        top_buttons_row.addWidget(self.erase_button)
        top_buttons_row.addWidget(self.help_button)
        top_buttons_row.addWidget(self.fullscreen_button)
        top_buttons_row.addWidget(self.toolbar)
        top_buttons_row.addStretch()
        controls_layout.addLayout(top_buttons_row)
        controls_layout.addWidget(self.grp_res_angulo)

        controls_layout.addWidget(grp_imp)
        controls_layout.addWidget(grp_line)
        controls_layout.addWidget(grp_toco)
        controls_layout.addWidget(grp_loss)
        controls_layout.addWidget(grp_ds)
        controls_layout.addWidget(self.grp_res_imp)
        controls_layout.addWidget(self.grp_res_gamma)
        controls_layout.addWidget(self.grp_res_lt)
        controls_layout.addWidget(self.grp_res_lossy)
        controls_layout.addWidget(self.grp_res_toco)
        controls_layout.addWidget(self.grp_res_ds)

        # ── Legenda da carta (visível só com Reta 90° ativa) ──────
        def _legend_row(label_text, value_lbl):
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(4)
            lbl = QLabel(label_text)
            lbl.setStyleSheet("color:#5a6a7a; font-size:11px;")
            value_lbl.setStyleSheet("font-weight:600; font-size:11px;")
            row.addWidget(lbl)
            row.addStretch()
            row.addWidget(value_lbl)
            return row

        grp_legend = QGroupBox("Parâmetros Escalonados Radialmente")
        lay_legend = QVBoxLayout()
        lay_legend.setContentsMargins(8, 4, 8, 6)
        lay_legend.setSpacing(3)
        lay_legend.addLayout(_legend_row("|Γ|  (RFL. COEFF, E OR I):",    self.reta_lbl_gamma_mag))
        lay_legend.addLayout(_legend_row("∠Γ:",                           self.reta_lbl_gamma_ang))
        lay_legend.addLayout(_legend_row("SWR:",                          self.reta_lbl_swr))
        lay_legend.addLayout(_legend_row("SWR em dBS:",                   self.reta_lbl_dbs))
        lay_legend.addLayout(_legend_row("Return Loss [dB]:",             self.reta_lbl_rl))
        lay_legend.addLayout(_legend_row("ATTEN. (dB):",                  self.reta_lbl_atten))
        lay_legend.addLayout(_legend_row("S.W.R. LOSS COEFF.:",           self.reta_lbl_swr_loss))
        lay_legend.addLayout(_legend_row("RFL. LOSS [dB]:",               self.reta_lbl_rfl_loss))
        lay_legend.addLayout(_legend_row("S.W. PEAK (CONST. P):",         self.reta_lbl_sw_peak))
        lay_legend.addLayout(_legend_row("|Γ|²  (REFL. COEFF, P):",       self.reta_lbl_pwr_refl))
        lay_legend.addLayout(_legend_row("TRANSM. COEFF, P:",             self.reta_lbl_transm_p))
        lay_legend.addLayout(_legend_row("TRANSM. COEFF, E OR I:",        self.reta_lbl_transm_ei))
        grp_legend.setLayout(lay_legend)
        grp_legend.setVisible(False)
        self.grp_legend = grp_legend

        controls_layout.addWidget(grp_legend)

        # Imagem do circuito do stub (toco simples ou duplo)
        self.stub_img_label = QLabel()
        self.stub_img_label.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        self.stub_img_label.setVisible(False)
        controls_layout.addSpacing(6)
        controls_layout.addWidget(self.stub_img_label)

        controls_layout.addStretch()

        scroll = QScrollArea()
        scroll.setWidget(controls_widget)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setFixedWidth(395)

        # ── Painel direito (carta) ────────────────────────────────
        right_layout = QVBoxLayout()
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(4)
        right_layout.addWidget(self.canvas)

        # ── Layout principal (horizontal) ─────────────────────────
        main_layout = QHBoxLayout()
        main_layout.setContentsMargins(6, 6, 6, 6)
        main_layout.setSpacing(8)
        main_layout.addWidget(scroll)
        main_layout.addLayout(right_layout, 1)

        self.setLayout(main_layout)

        # ── Stylesheet ────────────────────────────────────────────
        self.setStyleSheet("""
            QWidget {
                background-color: #f0f4f8;
                color: #18202a;
                font-family: 'Bahnschrift', 'Segoe UI', sans-serif;
                font-size: 13px;
            }
            QGroupBox {
                background-color: #ffffff;
                border: 1px solid #c7d3df;
                border-radius: 8px;
                margin-top: 14px;
                padding-top: 2px;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                subcontrol-position: top left;
                left: 10px;
                padding: 0 5px;
                color: #3a4f66;
                font-weight: 700;
                font-size: 11px;
                letter-spacing: 0.5px;
                text-transform: uppercase;
            }
            QLineEdit {
                background-color: #ffffff;
                border: 1px solid #b0bec8;
                border-radius: 5px;
                padding: 3px 5px;
                color: #18202a;
            }
            QLineEdit:focus {
                border: 1.5px solid #1164aa;
                background-color: #f5f9ff;
            }
            QFrame#inputPair {
                background-color: #ffffff;
                border: 1px solid #b0bec8;
                border-radius: 5px;
            }
            QFrame#inputPair QLabel#inputPairLabel {
                background: transparent;
                color: #5a6a7a;
                padding: 0px 2px 0px 5px;
                font-size: 12px;
            }
            QFrame#inputPair QLineEdit {
                border: none;
                border-radius: 0px;
                background: transparent;
                padding: 3px 4px;
            }
            QFrame#inputPair QLineEdit:focus {
                border: none;
                background: transparent;
            }
            QPushButton {
                background-color: #e8eef5;
                color: #18202a;
                border: 1px solid #b0bec8;
                border-radius: 5px;
                padding: 4px 8px;
                font-weight: 500;
            }
            QPushButton:hover {
                background-color: #d4e2ef;
                border-color: #7fa8cc;
            }
            QPushButton:pressed {
                background-color: #bfd3e8;
            }
            QPushButton:checked {
                background-color: #0f4c81;
                color: #ffffff;
                border-color: #0f4c81;
            }
            QPushButton:checked:hover {
                background-color: #1164aa;
            }
            QComboBox {
                background-color: #ffffff;
                border: 1px solid #b0bec8;
                border-radius: 5px;
                padding: 3px 6px;
                color: #18202a;
            }
            QComboBox:focus {
                border: 1.5px solid #1164aa;
            }
            QComboBox::drop-down {
                border: none;
                width: 18px;
            }
            QComboBox QAbstractItemView {
                background-color: #ffffff;
                border: 1px solid #b0bec8;
                border-radius: 4px;
                selection-background-color: #d4e2ef;
                selection-color: #18202a;
            }
            QSlider::groove:horizontal {
                height: 4px;
                background: #c7d3df;
                border-radius: 2px;
            }
            QSlider::handle:horizontal {
                background: #0f4c81;
                width: 14px;
                height: 14px;
                border-radius: 7px;
                margin: -5px 0;
            }
            QSlider::sub-page:horizontal {
                background: #1164aa;
                border-radius: 2px;
            }
            QLabel {
                background: transparent;
            }
            QScrollArea {
                background-color: #f0f4f8;
            }
            QScrollBar:vertical {
                background: #e8eef5;
                width: 8px;
                border-radius: 4px;
            }
            QScrollBar::handle:vertical {
                background: #a0b4c8;
                border-radius: 4px;
                min-height: 20px;
            }
            QScrollBar::handle:vertical:hover {
                background: #7fa8cc;
            }
            QScrollBar::add-line:vertical,
            QScrollBar::sub-line:vertical {
                height: 0px;
            }
            QWidget#mplToolbar {
                background-color: #f0f4f8;
            }
            QToolButton {
                background-color: #e8eef5;
                border: 1px solid #b0bec8;
                border-radius: 5px;
                padding: 4px;
            }
            QToolButton:hover {
                background-color: #d4e2ef;
                border-color: #7fa8cc;
            }
            QToolButton:pressed {
                background-color: #bfd3e8;
            }
            QToolButton:checked {
                background-color: #0f4c81;
                border-color: #0f4c81;
            }
            QToolButton:checked:hover {
                background-color: #1164aa;
            }
            QPushButton#iconToolButton {
                background-color: #e8eef5;
                border: 1px solid #b0bec8;
                border-radius: 5px;
                padding: 0px;
                font-size: 16px;
                font-weight: 700;
            }
            QPushButton#iconToolButton:hover {
                background-color: #d4e2ef;
                border-color: #7fa8cc;
            }
            QPushButton#iconToolButton:pressed {
                background-color: #bfd3e8;
            }
            QPushButton#iconToolButton:checked {
                background-color: #0f4c81;
                color: #ffffff;
                border-color: #0f4c81;
            }
            QPushButton#iconToolButton:checked:hover {
                background-color: #1164aa;
            }
        """)

        self.on_zoom_changed(self.zoom_slider.value())

    def _exit_ds_mode(self):
        """Limpa elementos do toco duplo e reseta o estado se estiver ativo."""
        if self.ds_step > 0:
            self.canvas._clear_double_stub()
            self.ds_step = 0
            self.ds_step_label.setText("Passo: —")
            self.ds_adv_btn.setEnabled(True)
            self.grp_res_ds.setVisible(False)
            self.canvas.draw_idle()

    def plot(self):
        self._exit_ds_mode()
        self._hide_all_res_panels()
        try:
            Z0 = float(self.z0_input.text())
            RL = float(self.rl_input.text())
            XL = float(self.xl_input.text())
        except ValueError:
            return
        if Z0 <= 0:
            QMessageBox.warning(self, "Valor inválido",
                "A impedância característica Z₀ deve ser um valor positivo.")
            return
        if RL < 0:
            QMessageBox.warning(self, "Valor inválido",
                "A resistência de carga Rₗ não pode ser negativa.")
            return
        self.canvas.plot_impedance(Z0, RL, XL)
        self._update_res_imp()

    def advance(self):
        self._exit_ds_mode()
        self.canvas.advance()
        self._update_res_gamma()

    def swr(self):
        self._exit_ds_mode()
        self.canvas.plot_swr()
        self._update_res_lt_swr()

    def calculate_lambda(self):
        self._exit_ds_mode()
        try:
            u_normalized = float(self.u_input.text())
            l = float(self.l_input.text())
            f = float(self.f_input.text())
        except ValueError:
            return
        if not (0 < u_normalized < 1):
            QMessageBox.warning(self, "Valor inválido",
                "A velocidade de propagação u deve estar entre 0 e 1 (exclusivo).")
            return
        if l < 0:
            QMessageBox.warning(self, "Valor inválido",
                "O comprimento físico ℓ não pode ser negativo.")
            return
        if f < 0:
            QMessageBox.warning(self, "Valor inválido",
                "A frequência f não pode ser negativa.")
            return
        self.canvas.plot_lambda(u_normalized * 3e8, l, f * 1e3)
        self._update_res_lt_lambda()

    def z_ent(self):
        self._exit_ds_mode()
        try:
            l_lambda = float(self.l_lambda_input.text())
        except ValueError:
            return
        if l_lambda < 0:
            QMessageBox.warning(self, "Valor inválido",
                "O comprimento normalizado ℓ/λ não pode ser negativo.")
            return
        self.canvas.plot_z_ent(l_lambda)

    def plot_lossy_gamma(self):
        self._exit_ds_mode()
        try:
            z_m = float(self.loss_z_input.text())
            alpha_np_m = float(self.loss_alpha_input.text())
            beta_rad_m = float(self.loss_beta_input.text())
        except ValueError:
            return
        if z_m < 0:
            QMessageBox.warning(self, "Valor inválido",
                "O comprimento z não pode ser negativo.")
            return
        if alpha_np_m < 0:
            QMessageBox.warning(self, "Valor inválido",
                "A constante de atenuação α não pode ser negativa.")
            return
        if beta_rad_m < 0:
            QMessageBox.warning(self, "Valor inválido",
                "A constante de fase β não pode ser negativa.")
            return
        if z_m > 100.0:
            QMessageBox.warning(self, "Comprimento limitado",
                f"O comprimento inserido ({z_m} m) excede o limite de 100 m.\n"
                "O cálculo será realizado com z = 100 m.")
        self.canvas.plot_lossy_reflection(z_m, alpha_np_m, beta_rad_m)
        self._update_res_lossy()

    def yc(self):
        self._exit_ds_mode()
        self.canvas.plot_admittance()
        self._update_res_imp()

    def vmax_vmin(self):
        self._exit_ds_mode()
        try:
            l_lambda = float(self.l_lambda_input.text())
        except ValueError:
            return
        if l_lambda < 0:
            QMessageBox.warning(self, "Valor inválido",
                "O comprimento normalizado ℓ/λ não pode ser negativo.")
            return
        self.canvas.compute_vmax_vmin(l_lambda)
        self._update_res_lt_vm()

    # ── Métodos de atualização dos painéis de resultado ──────────

    def _show_stub_image(self, filename):
        path = os.path.join(_base_dir(), 'images', filename)
        if not os.path.exists(path):
            self.stub_img_label.setVisible(False)
            return
        pm = QPixmap(path)
        if pm.isNull():
            self.stub_img_label.setVisible(False)
            return
        # Escala para caber na largura do painel (365px), mantendo proporção
        pm = pm.scaledToWidth(365, Qt.SmoothTransformation)
        self.stub_img_label.setPixmap(pm)
        self.stub_img_label.setVisible(True)

    def _hide_stub_image(self):
        self.stub_img_label.setVisible(False)

    def _hide_all_res_panels(self):
        for grp in (self.grp_res_imp, self.grp_res_gamma, self.grp_res_lt,
                    self.grp_res_lossy, self.grp_res_toco, self.grp_res_ds):
            grp.setVisible(False)
        self._hide_stub_image()

    def _update_res_imp(self):
        z = self.canvas.last_z
        if z is None:
            return
        r, x = np.real(z), np.imag(z)
        self.res_zc.setText(f"{r:.3f} {'+' if x >= 0 else '-'} j{abs(x):.3f}")
        try:
            yc = 1.0 / z
            yr, yi = np.real(yc), np.imag(yc)
            self.res_yc.setText(f"{yr:.3f} {'+' if yi >= 0 else '-'} j{abs(yi):.3f}")
        except Exception:
            self.res_yc.setText("—")
        self.grp_res_imp.setVisible(True)

    def _update_res_gamma(self):
        res = getattr(self.canvas, '_res_gamma', None)
        if res is None:
            return
        result, ang_deg = res
        self.res_gamma_mag.setText(f"{result:.6f}")
        self.res_gamma_ang.setText(f"{ang_deg:.2f}°")
        self.grp_res_gamma.setVisible(True)

    def _update_res_lt_lambda(self):
        res = getattr(self.canvas, '_res_lambda', None)
        if res is None:
            return
        lambda_val, l_lambda, l_graus = res
        self.res_lt_lambda.setText(f"{lambda_val:.2f} m")
        self.res_lt_llambda.setText(f"{l_lambda:.6f}λ")
        self.res_lt_graus.setText(f"{l_graus:.2f}°")
        self.grp_res_lt.setVisible(True)

    def _update_res_lt_swr(self):
        res = getattr(self.canvas, '_res_swr', None)
        if res is None:
            self.res_lt_swr.setText("—")
            return
        _, swr = res
        self.res_lt_swr.setText(f"{swr:.6f}")
        self.grp_res_gamma.setVisible(True)

    def _update_res_lt_vm(self):
        res = getattr(self.canvas, '_res_vm', None)
        if res is None:
            return
        rot, start, r_vals, r_lams, l_vals, l_lams = res
        self.res_lt_rot.setText(f"{rot:.2f}°")
        self.res_lt_inicio.setText(f"{start:.2f}°")
        if len(r_vals) == 1:
            self.res_lt_vmax.setText(f"{r_vals[0]:.2f}°  /  {r_lams[0]:.6f}λ")
        elif r_vals:
            self.res_lt_vmax.setText(f"{len(r_vals)} valores: {r_vals}")
        else:
            self.res_lt_vmax.setText("nenhum")
        if len(l_vals) == 1:
            self.res_lt_vmin.setText(f"{l_vals[0]:.2f}°  /  {l_lams[0]:.6f}λ")
        elif l_vals:
            self.res_lt_vmin.setText(f"{len(l_vals)} valores: {l_vals}")
        else:
            self.res_lt_vmin.setText("nenhum")
        self.grp_res_lt.setVisible(True)

    def _update_res_lossy(self):
        res = getattr(self.canvas, '_res_lossy', None)
        if res is None:
            return
        z_m, alpha, beta, mag_l, ang_l, mag_z, ang_z = res
        txt = (f"z = {z_m:.3f} m\n"
               f"α = {alpha:.4f} Np/m   β = {beta:.4f} rad/m\n"
               f"|ΓL| = {mag_l:.6f}   ∠ΓL = {ang_l:.2f}°\n"
               f"|Γ(z)| = {mag_z:.6f}   ∠Γ(z) = {ang_z:.2f}°")
        self.res_lossy_lbl.setText(txt)
        self.grp_res_lossy.setVisible(True)

    def _update_res_toco(self):
        solutions = getattr(self.canvas, '_res_toco', None)
        is_parallel = getattr(self.canvas, '_res_toco_is_parallel', True)
        if not solutions:
            return
        sym = 'yₛ' if is_parallel else 'zₛ'
        lines = []
        for idx, (D, L, b) in enumerate(solutions):
            letra = chr(ord('A') + idx)
            lines.append(f"Solução {letra}:\n  D = {D:.4f}λ   Lₜ = {L:.4f}λ\n  {sym} = {b:+.4f}j")
        self.res_toco_lbl.setText("\n".join(lines))
        self.grp_res_toco.setVisible(True)
        img = 'stub_parallel.jpg' if is_parallel else 'stub_series.jpg'
        self._show_stub_image(img)

    def _update_res_ds(self):
        txt = getattr(self.canvas, '_ds_step_text', None)
        if txt is None:
            return
        self.res_ds_lbl.setText(txt)
        self.grp_res_ds.setVisible(True)
        self._show_stub_image('double_stub.png')

    def open_help_dialog(self):
        dlg = HelpDialog(self)
        dlg.exec()

    def toggle_fullscreen(self, checked=None):
        if checked is None:
            checked = not self.isFullScreen()
        if checked:
            self.showFullScreen()
        else:
            self.showMaximized()
        self.fullscreen_button.setChecked(self.isFullScreen())

    def toggle_vertical_tool(self, checked):
        self.canvas.set_vertical_tool_enabled(checked)
        if checked:
            self._update_reta_legend()
        self.grp_legend.setVisible(checked)

    def _update_reta_legend(self):
        gamma = self.canvas.last_gamma
        all_labels = (
            self.reta_lbl_gamma_mag, self.reta_lbl_gamma_ang,
            self.reta_lbl_swr, self.reta_lbl_dbs,
            self.reta_lbl_rl, self.reta_lbl_atten,
            self.reta_lbl_swr_loss, self.reta_lbl_rfl_loss,
            self.reta_lbl_sw_peak, self.reta_lbl_pwr_refl,
            self.reta_lbl_transm_p, self.reta_lbl_transm_ei,
        )
        if gamma is None:
            for lbl in all_labels:
                lbl.setText("—")
            return

        mag  = abs(gamma)
        ang  = np.degrees(np.angle(gamma))
        pwr  = mag ** 2                                        # |Γ|²
        swr  = (1 + mag) / (1 - mag)   if mag < 1.0 else float('inf')
        dbs  = 20 * np.log10(swr)      if swr != float('inf') else float('inf')
        rl   = -20 * np.log10(mag)     if mag > 0  else float('inf')
        att  = -10 * np.log10(mag)     if mag > 0  else float('inf')   # ATTEN = -10·log₁₀|Γ|
        lsw  = (1 + pwr) / (1 - pwr)  if pwr < 1.0 else float('inf')  # S.W.R. LOSS COEFF.
        rfl  = -10 * np.log10(1 - pwr) if pwr < 1.0 else float('inf') # RFL. LOSS
        peak = np.sqrt(swr)            if swr != float('inf') else float('inf')  # S.W. PEAK
        tp   = 1.0 - pwr                                       # TRANSM. COEFF, P
        tei  = abs(1.0 + gamma)                                # TRANSM. COEFF, E OR I

        def fmt(v, decimals=4, unit=""):
            return f"{v:.{decimals}f}{unit}" if v != float('inf') else "∞" + unit

        self.reta_lbl_gamma_mag.setText(f"{mag:.6f}")
        self.reta_lbl_gamma_ang.setText(f"{ang:.2f}°")
        self.reta_lbl_swr.setText(fmt(swr))
        self.reta_lbl_dbs.setText(fmt(dbs, unit=" dB"))
        self.reta_lbl_rl.setText(fmt(rl, unit=" dB"))
        self.reta_lbl_atten.setText(fmt(att, unit=" dB"))
        self.reta_lbl_swr_loss.setText(fmt(lsw))
        self.reta_lbl_rfl_loss.setText(fmt(rfl, unit=" dB"))
        self.reta_lbl_sw_peak.setText(fmt(peak))
        self.reta_lbl_pwr_refl.setText(f"{pwr:.6f}")
        self.reta_lbl_transm_p.setText(f"{tp:.6f}")
        self.reta_lbl_transm_ei.setText(f"{tei:.6f}")

    def toggle_erase_tool(self, checked):
        self.canvas.set_erase_mode_enabled(checked)

    def toggle_angle_tool(self, checked):
        self.canvas.set_angle_tool_enabled(checked)
        self.grp_res_angulo.setVisible(checked)

    def toggle_angle_direction(self, checked):
        direction = 'carga' if checked else 'gerador'
        self.angle_dir_button.setText(f"Sentido: {'Carga' if checked else 'Gerador'}")
        self.canvas.set_angle_direction(direction)

    def _update_angle_labels(self, ang_text, len_text):
        self.res_angulo_deg.setText(ang_text)
        self.res_angulo_len.setText(len_text)

    def on_zoom_changed(self, value):
        self.zoom_label.setText(f"Zoom: {value}%")
        self.canvas.set_zoom_factor(value / 100.0)

    def casar_toco(self):
        self._exit_ds_mode()

        modo = self.toco_combo_mode.currentText()
        terminacao = self.toco_combo_term.currentText()

        print("Modo:", modo)
        print("Terminação:", terminacao)

        if modo == "Em Paralelo" and terminacao == "Curto-Circuito":
            self.canvas.plot_toco_parallel_short()
        elif modo == "Em Paralelo" and terminacao == "Aberto":
            self.canvas.plot_toco_parallel_open()
        elif modo == "Em Série" and terminacao == "Curto-Circuito":
            self.canvas.plot_toco_series_short()
        elif modo == "Em Série" and terminacao == "Aberto":
            self.canvas.plot_toco_series_open()
        self._update_res_toco()

    DS_MAX_STEP = 4

    def ds_advance(self):
        if self.ds_step < self.DS_MAX_STEP:
            self.ds_step += 1
        self._run_ds_step()

    def ds_back(self):
        if self.ds_step > 0:
            self.ds_step -= 1
        self._run_ds_step()

    def _run_ds_step(self):
        try:
            y0 = float(self.ds_y0_input.text())
            gL = float(self.ds_gL_input.text())
            bL = float(self.ds_bL_input.text())
            d  = float(self.ds_d_input.text())
        except ValueError:
            return
        if y0 <= 0:
            QMessageBox.warning(self, "Valor inválido",
                "A admitância característica Y₀ deve ser um valor positivo.")
            return
        if gL < 0:
            QMessageBox.warning(self, "Valor inválido",
                "A condutância de carga Gₗ não pode ser negativa.")
            return
        if d < 0:
            QMessageBox.warning(self, "Valor inválido",
                "A distância entre os tocos d(λ) não pode ser negativa.")
            return
        yL_norm = complex(gL, bL) / y0
        if self.ds_step == 1:
            self._hide_all_res_panels()
            self.canvas.draw_chart()
        self.ds_adv_btn.setEnabled(self.ds_step < self.DS_MAX_STEP)
        self.ds_step_label.setText(f"Passo: {self.ds_step}")
        self.canvas.plot_double_stub_step(self.ds_step, yL_norm, d)
        self._update_res_ds()


class StartWindow(QWidget):

    def __init__(self):
        super().__init__()
        self.setWindowTitle("SmithPy - Inicializacao")
        app_icon = load_app_icon()
        if app_icon is not None:
            self.setWindowIcon(app_icon)
        self.main_window = None

        self.bg_pixmap_orig = self.load_background()
        self.bg_label = QLabel(self)
        self.bg_label.setGeometry(self.rect())
        self.bg_label.lower()

        root = QVBoxLayout()
        root.setContentsMargins(60, 50, 60, 50)
        root.setSpacing(0)

        top_badge = QLabel("UNIVERSIDADE FEDERAL DO PARÁ")
        top_badge.setObjectName("topBadge")
        top_badge.setAlignment(Qt.AlignHCenter | Qt.AlignVCenter)
        root.addWidget(top_badge)

        ufpa_logo = QLabel()
        ufpa_logo.setObjectName("ufpaLogo")
        ufpa_logo.setAlignment(Qt.AlignHCenter | Qt.AlignVCenter)

        logo_pixmap = self.load_ufpa_logo()
        if logo_pixmap is not None:
            ufpa_logo.setPixmap(logo_pixmap.scaledToHeight(300, Qt.SmoothTransformation))
        else:
            ufpa_logo.setText("Logo UFPA")

        itec_logo = QLabel()
        itec_logo.setObjectName("itecLogo")
        itec_logo.setAlignment(Qt.AlignHCenter | Qt.AlignVCenter)

        itec_pixmap = self.load_itec_logo()
        if itec_pixmap is not None:
            itec_logo.setPixmap(itec_pixmap.scaledToHeight(170, Qt.SmoothTransformation))
        else:
            itec_logo.setText("Logo ITEC")

        logos_row = QHBoxLayout()
        logos_row.setSpacing(24)
        logos_row.addStretch(1)
        logos_row.addWidget(ufpa_logo)
        logos_row.addWidget(itec_logo)
        logos_row.addStretch(1)

        root.addSpacing(6)
        root.addLayout(logos_row)

        root.addStretch(1)

        card = QFrame()
        card.setObjectName("launchCard")
        card.setMaximumWidth(3000)
        card_layout = QVBoxLayout()
        card_layout.setContentsMargins(100, 40, 100, 40)
        card_layout.setSpacing(10)

        title = QLabel("SmithPy")
        title.setObjectName("title")
        title.setAlignment(Qt.AlignCenter)

        subtitle = QLabel("Analise de Parâmetros de Linhas de Transmissão de Forma Visual e Precisa")
        subtitle.setObjectName("subtitle")
        subtitle.setWordWrap(False)
        subtitle.setAlignment(Qt.AlignCenter)

        start_button = QPushButton("INICIAR")
        start_button.setObjectName("startButton")
        start_button.setCursor(Qt.PointingHandCursor)
        start_button.setFixedSize(240, 56)
        start_button.clicked.connect(self.open_main_window)

        start_row = QHBoxLayout()
        start_row.addStretch(1)
        start_row.addWidget(start_button)
        start_row.addStretch(1)

        developer = QLabel("Desenvolvido por Tsuyoshi F. Yoshikawa")
        developer.setObjectName("developer")
        developer.setAlignment(Qt.AlignCenter)

        card_layout.addWidget(title)
        card_layout.addWidget(subtitle)
        card_layout.addSpacing(12)
        card_layout.addLayout(start_row)
        card.setLayout(card_layout)

        card_row = QHBoxLayout()
        card_row.addStretch(1)
        card_row.addWidget(card)
        card_row.addStretch(1)
        root.addLayout(card_row)
        root.addStretch(4)
        root.addWidget(developer, alignment=Qt.AlignHCenter | Qt.AlignBottom)

        self.setLayout(root)
        self.resize(1100, 700)

        self.setStyleSheet(
            """
            QWidget {
                background: transparent;
                color: #18202a;
                font-family: 'Bahnschrift', 'Segoe UI', sans-serif;
            }
            #topBadge {
                color: #000000;
                font-size: 20px;
                font-weight: 700;
                letter-spacing: 2px;
            }
            #ufpaLogo {
                color: #d6e0ea;
                font-size: 12px;
                min-height: 88px;
            }
            #launchCard {
                background: qlineargradient(
                    x1: 0, y1: 0,
                    x2: 1, y2: 1,
                    stop: 0 #ffffff,
                    stop: 1 #dfe8f2
                );
                border: 1px solid #c7d3df;
                border-radius: 20px;
            }
            #title {
                color: #0f2238;
                font-size: 68px;
                font-weight: 700;
            }
            #subtitle {
                color: #45586c;
                font-size: 17px;
                font-weight: 500;
            }
            #startButton {
                background-color: #0f4c81;
                color: #ffffff;
                border: none;
                border-radius: 12px;
                font-size: 18px;
                font-weight: 700;
                padding: 10px 20px;
            }
            #startButton:hover {
                background-color: #1164aa;
            }
            #startButton:pressed {
                background-color: #0b3b66;
            }
            #developer {
                color: #000000;
                font-size: 13px;
                font-style: italic;
            }
            """
        )

    def load_background(self):
        base_dir = getattr(sys, "_MEIPASS", _base_dir())
        file_candidates = [
            os.path.join(base_dir, "images", "background.png"),
            os.path.join(_base_dir(), "images", "background.png"),
        ]

        for path in file_candidates:
            if os.path.exists(path):
                p = QPixmap(path)
                if not p.isNull():
                    return p

        return None

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.bg_label.setGeometry(self.rect())
        self._update_background_pixmap()

    def _update_background_pixmap(self):
        if self.bg_pixmap_orig is None or self.bg_pixmap_orig.isNull():
            return
        size = self.size()
        if size.width() <= 0 or size.height() <= 0:
            return
        scaled = self.bg_pixmap_orig.scaled(
            size, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation
        )
        x = (scaled.width() - size.width()) // 2
        y = (scaled.height() - size.height()) // 2
        cropped = scaled.copy(x, y, size.width(), size.height())
        self.bg_label.setPixmap(cropped)

    def load_ufpa_logo(self):
        base_dir = getattr(sys, "_MEIPASS", _base_dir())
        file_candidates = [
            os.path.join(base_dir, "images", "ufpa_logo.png"),
            os.path.join(_base_dir(), "images", "ufpa_logo.png"),
        ]

        for path in file_candidates:
            if os.path.exists(path):
                p = QPixmap(path)
                if not p.isNull():
                    return p

        return None

    def load_itec_logo(self):
        base_dir = getattr(sys, "_MEIPASS", _base_dir())
        file_candidates = [
            os.path.join(base_dir, "images", "1.jpg"),
            os.path.join(_base_dir(), "images", "1.jpg"),
        ]

        for path in file_candidates:
            if os.path.exists(path):
                p = QPixmap(path)
                if not p.isNull():
                    return p

        return None

    def open_main_window(self):
        self.main_window = MainWindow()
        self.main_window.showMaximized()
        self.close()\


if __name__ == "__main__":
    if sys.platform == "win32":
        # Sem isso, o Windows agrupa a janela sob o ícone do próprio
        # python.exe na barra de tarefas, ignorando o ícone definido via Qt.
        import ctypes
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                "UFPA.FEEB.CartaDeSmith.TCC"
            )
        except Exception:
            pass

    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app_icon = load_app_icon()
    if app_icon is not None:
        app.setWindowIcon(app_icon)
    window = StartWindow()
    window.showMaximized()
    try:
        import pyi_splash
        pyi_splash.close()
    except ImportError:
        pass
    sys.exit(app.exec())
