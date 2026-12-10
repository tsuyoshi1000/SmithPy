import os
import sys
import numpy as np

from PySide6.QtCore import Qt, QPointF, QRect, QSize
from PySide6.QtGui import QPixmap, QIcon, QPainter
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QLineEdit, QPushButton, QComboBox, QFrame, QSlider,
    QGroupBox, QScrollArea, QMessageBox, QDialog, QListWidget
)
from PySide6.QtPdf import QPdfDocument
from PySide6.QtPdfWidgets import QPdfView

import smith_math as sm
from smith_canvas import SmithChartView
from smith_export import save_figure as export_smith_figure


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
            w.setFixedWidth(50)

        self.impedance_admittance_mode = False  # False = entrada em impedancia, True = admitancia
        self.imp_mode_button = QPushButton("⇄")
        self.imp_mode_button.setObjectName("iconToolButton")
        self.imp_mode_button.setCheckable(True)
        self.imp_mode_button.setFixedSize(28, 28)
        self.imp_mode_button.clicked.connect(self.toggle_impedance_mode)

        self.u_input = QLineEdit("0.6")
        self.l_input = QLineEdit("30")
        self.f_input = QLineEdit("2")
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
        self.zoom_slider.setValue(100)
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
        self.ds_d1_input = QLineEdit("0.0")
        self.ds_d_input  = QLineEdit("0.4")
        for w in (self.ds_y0_input, self.ds_gL_input, self.ds_bL_input, self.ds_d1_input, self.ds_d_input):
            w.setFixedWidth(46)

        self.ds_impedance_mode = False  # False = entrada em admitancia, True = impedancia
        self.ds_mode_button = QPushButton("⇄")
        self.ds_mode_button.setObjectName("iconToolButton")
        self.ds_mode_button.setCheckable(True)
        self.ds_mode_button.setFixedSize(28, 28)
        self.ds_mode_button.clicked.connect(self.toggle_ds_mode)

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
        self.imp_mode_button.setToolTip("Alterna a entrada entre impedância (Z₀, R_L, X_L) e admitância (Y₀, G_L, B_L)")
        self.plot_button.setToolTip("Plota a impedância normalizada zc = Z<sub>L</sub> / Z₀ na carta")
        self.yc_button.setToolTip("Plota a admitância normalizada yc = 1 / zc (ponto oposto)")
        self.advance_button.setToolTip("Calcula e plota o coeficiente de reflexão Γ")
        self.swr_button.setToolTip("Plota a circunferência de SWR (Razão de Onda Estacionária)")
        self.u_input.setToolTip("Velocidade de propagação relativa (0 a 1), onde 1 = c = 3×10⁸ m/s")
        self.l_input.setToolTip("Comprimento físico da linha de transmissão (m)")
        self.f_input.setToolTip("Frequência de operação (MHz)")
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
        self.ds_d1_input.setToolTip("Distância entre a carga e o toco 1 (mais próximo da carga), em λ — desloca Yₗ ao longo do círculo de SWR constante")
        self.ds_d_input.setToolTip("Distância entre o toco 1 e o toco 2 (d₂), em λ")
        self.ds_mode_button.setToolTip("Alterna a entrada entre admitância (Y₀, G_L, B_L) e impedância (Z₀, R_L, X_L)")
        self.ds_back_btn.setToolTip("Volta ao passo anterior do procedimento de toco duplo")
        self.ds_adv_btn.setToolTip("Avança para o próximo passo do procedimento de toco duplo")

        # ── Canvas & Salvar ───────────────────────────────────────
        self.canvas = SmithChartView()
        self.canvas.coord_callback = self.coord_label.setText
        self.canvas.zoom_changed_callback = self._on_canvas_zoom_changed
        self.save_button = QPushButton("💾")
        self.save_button.setObjectName("iconToolButton")
        self.save_button.setFixedSize(34, 34)
        self.save_button.setToolTip("Salvar imagem da Carta de Smith (PNG/JPEG/TIFF/BMP/PDF/SVG)")
        self.save_button.clicked.connect(
            lambda: export_smith_figure(self.canvas, self, panel=self._export_panel()))

        self.reset_button = QPushButton("↺")
        self.reset_button.setObjectName("iconToolButton")
        self.reset_button.setFixedSize(34, 34)
        self.reset_button.setToolTip("Reseta a carta (limpa tudo e volta ao estado inicial)")
        self.reset_button.clicked.connect(self.reset_chart)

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
            frame.label_widget = lbl
            return frame

        # ── Linhas de controle ────────────────────────────────────
        r_z = _hrow()
        self._imp_z0_frame = _li("Z₀:", self.z0_input)
        r_z.addWidget(self._imp_z0_frame)
        r_z.addSpacing(3)
        self._imp_rl_frame = _li("<html>R<sub>L</sub>:</html>", self.rl_input)
        r_z.addWidget(self._imp_rl_frame)
        r_z.addSpacing(3)
        self._imp_xl_frame = _li("<html>X<sub>L</sub>:</html>", self.xl_input)
        r_z.addWidget(self._imp_xl_frame)
        r_z.addSpacing(3)
        r_z.addWidget(self.imp_mode_button)

        r_action = _hrow()
        r_action.addWidget(self.plot_button)
        r_action.addSpacing(2)
        r_action.addWidget(self.advance_button)
        r_action.addSpacing(2)
        r_action.addWidget(self.swr_button)
        r_action.addSpacing(2)
        r_action.addWidget(self.yc_button)
        r_action.addSpacing(8)
        r_action.addWidget(self.coord_label)
        r_action.addStretch()

        r_lambda = _hrow()
        r_lambda.addWidget(_li("u:", self.u_input))
        r_lambda.addSpacing(3)
        r_lambda.addWidget(_li("ℓ (m):", self.l_input))
        r_lambda.addSpacing(3)
        r_lambda.addWidget(_li("f (MHz):", self.f_input))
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
        self._ds_y0_frame = _li("Y₀:", self.ds_y0_input)
        r_ds_in.addWidget(self._ds_y0_frame)
        r_ds_in.addSpacing(3)
        self._ds_gL_frame = _li("<html>G<sub>L</sub>:</html>", self.ds_gL_input)
        r_ds_in.addWidget(self._ds_gL_frame)
        r_ds_in.addSpacing(3)
        self._ds_bL_frame = _li("<html>B<sub>L</sub>:</html>", self.ds_bL_input)
        r_ds_in.addWidget(self._ds_bL_frame)
        r_ds_in.addSpacing(3)
        r_ds_in.addWidget(self.ds_mode_button)

        r_ds_in2 = _hrow()
        r_ds_in2.addWidget(_li("<html>d<sub>1</sub>(λ):</html>", self.ds_d1_input))
        r_ds_in2.addSpacing(3)
        r_ds_in2.addWidget(_li("<html>d<sub>2</sub>(λ):</html>", self.ds_d_input))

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
        grp_ds   = _group("Toco Duplo - Curto-Circuito/Paralelo", r_ds_in, r_ds_in2, r_ds_ctrl)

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
            # fonte concreta (e nao a generica "monospace"): no SVG exportado, o
            # navegador precisa usar a mesma fonte que o Qt usou para posicionar o texto
            value_lbl.setStyleSheet("font-size:11px; font-family:Consolas;")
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
        self.res_lt_zent    = QLabel("—")
        self.res_lt_rot     = QLabel("—")
        self.res_lt_inicio  = QLabel("—")
        self.res_lt_vmax    = QLabel("—")
        self.res_lt_vmin    = QLabel("—")
        # posicoes de Vmax/Vmin (uma por linha), logo abaixo da quantidade
        self.res_lt_vmax_det = QLabel("")
        self.res_lt_vmin_det = QLabel("")
        self.grp_res_lt = _res_group(
            "Linha de Transmissão",
            _res_row("λ =",            self.res_lt_lambda),
            _res_row("ℓ/λ =",          self.res_lt_llambda),
            _res_row("ℓ (°) =",        self.res_lt_graus),
            _res_row("Zent =",         self.res_lt_zent),
            _res_row("Rotação total =", self.res_lt_rot),
            _res_row("Início ∠Γ =",    self.res_lt_inicio),
            _res_row("Vmáx",           self.res_lt_vmax),
            _res_block(self.res_lt_vmax_det),
            _res_row("Vmín",           self.res_lt_vmin),
            _res_block(self.res_lt_vmin_det),
        )
        for det in (self.res_lt_vmax_det, self.res_lt_vmin_det):
            det.setStyleSheet("font-size:11px; font-family:Consolas; padding-left:12px;")
            det.setVisible(False)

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
        self.res_ds_lbl.setTextFormat(Qt.RichText)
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
        top_buttons_row.addWidget(self.reset_button)
        top_buttons_row.addWidget(self.angle_button)
        top_buttons_row.addWidget(self.erase_button)
        top_buttons_row.addWidget(self.help_button)
        top_buttons_row.addWidget(self.fullscreen_button)
        top_buttons_row.addWidget(self.save_button)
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

        # o que entra no painel da imagem exportada: tudo abaixo da barra de botoes
        self._controls_widget = controls_widget
        self._export_widgets = [
            self.grp_res_angulo, grp_imp, grp_line, grp_toco, grp_loss, grp_ds,
            self.grp_res_imp, self.grp_res_gamma, self.grp_res_lt, self.grp_res_lossy,
            self.grp_res_toco, self.grp_res_ds, grp_legend, self.stub_img_label,
        ]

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

    def reset_chart(self):
        """Limpa a carta e volta ao estado inicial, sem precisar reclicar em
        Zc para um novo calculo nem navegar pelos passos do toco duplo so
        para atualizar os dados de entrada."""
        self._exit_ds_mode()
        self._hide_all_res_panels()
        self.canvas.draw_chart()

        if self.vertical_button.isChecked():
            self.vertical_button.setChecked(False)
        self.canvas.set_vertical_tool_enabled(False)
        self.grp_legend.setVisible(False)

        if self.erase_button.isChecked():
            self.erase_button.setChecked(False)
        self.canvas.set_erase_mode_enabled(False)

        if self.angle_button.isChecked():
            self.angle_button.setChecked(False)
        self.canvas.set_angle_tool_enabled(False)
        self.grp_res_angulo.setVisible(False)

        self.zoom_slider.setValue(100)
        self.coord_label.setText("z = —")

    def toggle_impedance_mode(self, checked):
        self.impedance_admittance_mode = checked
        if checked:
            self._imp_z0_frame.label_widget.setText("Y₀:")
            self._imp_rl_frame.label_widget.setText("<html>G<sub>L</sub>:</html>")
            self._imp_xl_frame.label_widget.setText("<html>B<sub>L</sub>:</html>")
            self.z0_input.setToolTip("Admitância característica da linha Y₀ (S)")
            self.rl_input.setToolTip("Parte real da admitância de carga G<sub>L</sub> (S)")
            self.xl_input.setToolTip("Parte imaginária da admitância de carga B<sub>L</sub> (S)")
        else:
            self._imp_z0_frame.label_widget.setText("Z₀:")
            self._imp_rl_frame.label_widget.setText("<html>R<sub>L</sub>:</html>")
            self._imp_xl_frame.label_widget.setText("<html>X<sub>L</sub>:</html>")
            self.z0_input.setToolTip("Impedância característica da linha Z₀ (Ω)")
            self.rl_input.setToolTip("Parte real da impedância de carga R<sub>L</sub> (Ω)")
            self.xl_input.setToolTip("Parte imaginária da impedância de carga X<sub>L</sub> (Ω)")

    def plot(self):
        self._exit_ds_mode()
        self._hide_all_res_panels()
        try:
            v0 = float(self.z0_input.text())
            v1 = float(self.rl_input.text())
            v2 = float(self.xl_input.text())
        except ValueError:
            return

        if self.impedance_admittance_mode:
            if v0 <= 0:
                QMessageBox.warning(self, "Valor inválido",
                    "A admitância característica Y₀ deve ser um valor positivo.")
                return
            if v1 < 0:
                QMessageBox.warning(self, "Valor inválido",
                    "A condutância de carga Gₗ não pode ser negativa.")
                return
            yL_norm = complex(v1, v2) / v0
            if yL_norm == 0:
                QMessageBox.warning(self, "Valor inválido",
                    "A admitância de carga não pode ser nula.")
                return
            zL_norm = 1.0 / yL_norm
            self.canvas.plot_impedance(1.0, zL_norm.real, zL_norm.imag)
        else:
            if v0 <= 0:
                QMessageBox.warning(self, "Valor inválido",
                    "A impedância característica Z₀ deve ser um valor positivo.")
                return
            if v1 < 0:
                QMessageBox.warning(self, "Valor inválido",
                    "A resistência de carga Rₗ não pode ser negativa.")
                return
            self.canvas.plot_impedance(v0, v1, v2)
        self._update_res_imp()
        # com Parametros ligado, o redesenho da carta apagou as guias: refaz as
        # guias e os valores do painel para a nova carga
        if self.vertical_button.isChecked():
            self.canvas.set_vertical_tool_enabled(True)
            self._update_reta_legend()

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
        # u = 1 e permitido: propagacao na velocidade da luz (vacuo / linha a ar)
        if not (0 < u_normalized <= 1):
            QMessageBox.warning(self, "Valor inválido",
                "A velocidade de propagação u deve ser maior que 0 e no máximo 1 "
                "(u = 1 corresponde à velocidade de propagação no vácuo).")
            return
        if l < 0:
            QMessageBox.warning(self, "Valor inválido",
                "O comprimento físico ℓ não pode ser negativo.")
            return
        if f <= 0:
            QMessageBox.warning(self, "Valor inválido",
                "A frequência f deve ser maior que zero.")
            return
        self.canvas.compute_lambda(u_normalized * 3e8, l, f * 1e6)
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
        self._update_res_zent()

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
        if not np.isfinite(l_lambda * 720.0):
            QMessageBox.warning(self, "Valor inválido",
                "O comprimento normalizado ℓ/λ é grande demais para o cálculo.")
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
        """Esconde os paineis de resultado e apaga os valores escritos neles.
        So esconder nao basta: varios resultados dividem o mesmo painel (o de
        Linha de Transmissao mostra lambda, Zent e Vmax/Vmin), e ao reabri-lo
        por uma ferramenta voltavam os valores de calculos anteriores."""
        for grp in (self.grp_res_imp, self.grp_res_gamma, self.grp_res_lt,
                    self.grp_res_lossy, self.grp_res_toco, self.grp_res_ds):
            grp.setVisible(False)
        for lbl in (self.res_zc, self.res_yc,
                    self.res_gamma_mag, self.res_gamma_ang, self.res_lt_swr,
                    self.res_lt_lambda, self.res_lt_llambda, self.res_lt_graus,
                    self.res_lt_zent, self.res_lt_rot, self.res_lt_inicio,
                    self.res_lt_vmax, self.res_lt_vmin,
                    self.res_lossy_lbl, self.res_toco_lbl, self.res_ds_lbl):
            lbl.setText("—")
        for det in (self.res_lt_vmax_det, self.res_lt_vmin_det):
            det.setText("")
            det.setVisible(False)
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

    def _update_res_zent(self):
        res = getattr(self.canvas, '_res_zent', None)
        if res is None:
            return
        z_ent_norm, mag, ang_deg = res
        r, x = np.real(z_ent_norm), np.imag(z_ent_norm)
        self.res_lt_zent.setText(
            f"{r:.4f} {'+' if x >= 0 else '-'} j{abs(x):.4f}  (|Γ|={mag:.4f}, ∠Γ={ang_deg:.2f}°)"
        )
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
        rot, start, vmax, vmin = res
        self.res_lt_rot.setText(f"{rot:.2f}°")
        self.res_lt_inicio.setText(f"{start:.2f}°")
        for (count, first, listed), count_lbl, det_lbl in (
                (vmax, self.res_lt_vmax, self.res_lt_vmax_det),
                (vmin, self.res_lt_vmin, self.res_lt_vmin_det)):
            if count == 0:
                count_lbl.setText("nenhum")
            elif count > len(listed):
                count_lbl.setText(f"{count} valores (a cada 0.5λ)")
            else:
                count_lbl.setText("1 valor" if count == 1 else f"{count} valores")
            det_lbl.setText(self._format_vm_positions(count, first, listed))
            det_lbl.setVisible(count > 0)
        self.grp_res_lt.setVisible(True)

    @staticmethod
    def _format_vm_positions(count, first, listed):
        """Uma posicao por linha (graus / comprimento de onda, a partir da carga).
        Se houver mais posicoes do que as listadas, mostra so as primeiras, a
        ultima e a formula geral: cada uma fica 0,5 lambda (360 graus) apos a
        anterior. Assim o texto tem tamanho fixo mesmo para linhas muito longas."""
        lines = [f"{d:.2f}°  /  {d / 720.0:.6f}λ" for d in listed]
        if count > len(listed):
            last = first + (count - 1) * 360.0
            lines.append("⋮")
            lines.append(f"{last:.2f}°  /  {last / 720.0:.6f}λ  (n = {count})")
            lines.append(f"dₙ = {first / 720.0:.6f}λ + (n − 1)·0.5λ")
        return "\n".join(lines)

    def _update_res_lossy(self):
        res = getattr(self.canvas, '_res_lossy', None)
        if res is None:
            return
        z_m, alpha, beta, mag_l, ang_l, mag_z, ang_z, z_in_norm = res
        r, x = np.real(z_in_norm), np.imag(z_in_norm)
        txt = (f"z = {z_m:.3f} m\n"
               f"α = {alpha:.4f} Np/m   β = {beta:.4f} rad/m\n"
               f"|ΓL| = {mag_l:.6f}   ∠ΓL = {ang_l:.2f}°\n"
               f"|Γ(z)| = {mag_z:.6f}   ∠Γ(z) = {ang_z:.2f}°\n"
               f"zₑₙₜ(z) = {r:.4f} {'+' if x >= 0 else '-'} j{abs(x):.4f}")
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
        img = 'stub_parallel.png' if is_parallel else 'stub_series.png'
        self._show_stub_image(img)

    def _update_res_ds(self):
        txt = getattr(self.canvas, '_ds_step_text', None)
        if txt is None:
            return
        self.res_ds_lbl.setText(txt)
        self.grp_res_ds.setVisible(True)
        self._show_stub_image('double_stub.png')

    def _export_panel(self):
        """Painel de controles para a imagem exportada: o widget e o trecho dele
        que vai do primeiro grupo visivel ate o ultimo (sem a barra de botoes do
        topo nem o espaco vazio do fim). Os resultados ocultos ficam de fora."""
        visible = [w for w in self._export_widgets if w.isVisibleTo(self._controls_widget)]
        if not visible:
            return None
        top = max(min(w.geometry().top() for w in visible) - 4, 0)
        bottom = max(w.geometry().bottom() for w in visible) + 6
        return self._controls_widget, QRect(0, top, self._controls_widget.width(), bottom - top)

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

        # mesmas formulas do motor matematico (smith_math); |Γ| = 0 ou 1 dao
        # divisao por zero / log de zero, que viram infinito e aparecem como "∞"
        with np.errstate(divide='ignore', invalid='ignore'):
            mag  = float(sm.complex_magnitude(gamma))
            ang  = float(np.degrees(np.angle(gamma)))
            pwr  = float(sm.reflection_coefficient_power(gamma))      # |Γ|²
            swr  = float(sm.swr_from_gamma(gamma))
            dbs  = float(sm.dbs_from_swr(swr))
            rl   = float(sm.return_loss_db(gamma))
            att  = float(sm.attenuation_db(gamma))                    # ATTEN = -10·log₁₀|Γ|
            lsw  = float(sm.swr_loss_coefficient(gamma))              # S.W.R. LOSS COEFF.
            rfl  = float(sm.rfl_loss_db(gamma))                       # RFL. LOSS
            peak = float(sm.sw_peak_constant_p(gamma))                # S.W. PEAK
            tp   = float(sm.transmission_coefficient_power(gamma))    # TRANSM. COEFF, P
            tei  = float(sm.transmission_coefficient_ei(gamma))       # TRANSM. COEFF, E OR I = |1+Γ|

        def fmt(v, decimals=4, unit=""):
            if not np.isfinite(v):
                return "∞" + unit
            if abs(v) < 0.5 * 10 ** -decimals:
                v = 0.0   # evita "-0.0000" (ex.: -20·log10(1) = -0.0)
            return f"{v:.{decimals}f}{unit}"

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

    def _on_canvas_zoom_changed(self, zoom_factor):
        # sincroniza o slider quando o zoom muda por fora dele (ex.: scroll do mouse)
        value = int(round(zoom_factor * 100))
        if value == self.zoom_slider.value():
            return
        self.zoom_slider.blockSignals(True)
        self.zoom_slider.setValue(value)
        self.zoom_slider.blockSignals(False)
        self.zoom_label.setText(f"Zoom: {value}%")

    def casar_toco(self):
        self._exit_ds_mode()

        modo = self.toco_combo_mode.currentText()
        terminacao = self.toco_combo_term.currentText()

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

    def toggle_ds_mode(self, checked):
        self.ds_impedance_mode = checked
        if checked:
            self._ds_y0_frame.label_widget.setText("Z₀:")
            self._ds_gL_frame.label_widget.setText("<html>R<sub>L</sub>:</html>")
            self._ds_bL_frame.label_widget.setText("<html>X<sub>L</sub>:</html>")
            self.ds_y0_input.setToolTip("Impedância característica da linha Z₀ (Ω)")
            self.ds_gL_input.setToolTip("Parte real da impedância de carga R<sub>L</sub> (Ω)")
            self.ds_bL_input.setToolTip("Parte imaginária da impedância de carga X<sub>L</sub> (Ω)")
        else:
            self._ds_y0_frame.label_widget.setText("Y₀:")
            self._ds_gL_frame.label_widget.setText("<html>G<sub>L</sub>:</html>")
            self._ds_bL_frame.label_widget.setText("<html>B<sub>L</sub>:</html>")
            self.ds_y0_input.setToolTip("Admitância característica da linha Y₀ (S)")
            self.ds_gL_input.setToolTip("Parte real da admitância de carga G<sub>L</sub> (S)")
            self.ds_bL_input.setToolTip("Parte imaginária da admitância de carga B<sub>L</sub> (S)")

    def _run_ds_step(self):
        if self.ds_step == 0:
            # voltou ate o passo 0: apaga o desenho e tambem o painel e a figura
            # do toco duplo (antes o painel ficava com o texto do passo 1)
            self.canvas._clear_double_stub()
            self.ds_adv_btn.setEnabled(True)
            self.ds_step_label.setText("Passo: —")
            self.grp_res_ds.setVisible(False)
            self._hide_stub_image()
            return

        try:
            v0 = float(self.ds_y0_input.text())
            v1 = float(self.ds_gL_input.text())
            v2 = float(self.ds_bL_input.text())
            d1 = float(self.ds_d1_input.text())
            d2 = float(self.ds_d_input.text())
        except ValueError:
            return

        if d1 < 0:
            QMessageBox.warning(self, "Valor inválido",
                "A distância d₁ (carga → toco 1) não pode ser negativa.")
            return
        if d2 < 0:
            QMessageBox.warning(self, "Valor inválido",
                "A distância d₂ (toco 1 → toco 2) não pode ser negativa.")
            return

        if self.ds_impedance_mode:
            if v0 <= 0:
                QMessageBox.warning(self, "Valor inválido",
                    "A impedância característica Z₀ deve ser um valor positivo.")
                return
            if v1 < 0:
                QMessageBox.warning(self, "Valor inválido",
                    "A resistência de carga Rₗ não pode ser negativa.")
                return
            zL_norm = complex(v1, v2) / v0
            if zL_norm == 0:
                QMessageBox.warning(self, "Valor inválido",
                    "A impedância de carga não pode ser nula.")
                return
            yL_norm = 1.0 / zL_norm
        else:
            if v0 <= 0:
                QMessageBox.warning(self, "Valor inválido",
                    "A admitância característica Y₀ deve ser um valor positivo.")
                return
            if v1 < 0:
                QMessageBox.warning(self, "Valor inválido",
                    "A condutância de carga Gₗ não pode ser negativa.")
                return
            yL_norm = complex(v1, v2) / v0

        if self.ds_step == 1:
            self._hide_all_res_panels()
            self.canvas.draw_chart()
        self.ds_adv_btn.setEnabled(self.ds_step < self.DS_MAX_STEP)
        self.ds_step_label.setText(f"Passo: {self.ds_step}")
        self.canvas.plot_double_stub_step(self.ds_step, yL_norm, d1, d2)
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

        # logos da faculdade (FEEB) e do grupo de pesquisa (GEDAE), abaixo do
        # cartao; as alturas sao para uma tela de 1080 px e sao reduzidas em
        # janelas menores (ver _update_partner_logos)
        partners_row = QHBoxLayout()
        partners_row.setSpacing(56)
        partners_row.addStretch(1)
        self.partner_logos = []
        self._partner_logo_scale = None
        for name, height, fallback in (("feeb_logo", 130, "Logo FEEB"),
                                       ("gedae_logo", 145, "Logo GEDAE")):
            partner_logo = QLabel(fallback)  # trocado pela imagem, se ela existir
            partner_logo.setAlignment(Qt.AlignHCenter | Qt.AlignVCenter)
            partners_row.addWidget(partner_logo)
            self.partner_logos.append((partner_logo, name, height))
        partners_row.addStretch(1)

        root.addLayout(card_row)
        root.addStretch(2)
        root.addLayout(partners_row)
        root.addStretch(1)
        root.addWidget(developer, alignment=Qt.AlignHCenter | Qt.AlignBottom)

        self.setLayout(root)
        self.resize(1100, 700)
        self._update_partner_logos()

        self.setStyleSheet(
            """
            QWidget {
                background: transparent;
                color: #18202a;
                font-family: 'Bahnschrift', 'Segoe UI', sans-serif;
            }
            #topBadge {
                color: #000000;
                font-size: 30px;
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
                font-size: 20px;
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
        self._update_partner_logos()

    def _update_partner_logos(self):
        """Escala os logos FEEB/GEDAE com a altura da janela (100% em 1080 px,
        no minimo 60%), para nao invadirem o cartao e o credito em telas menores."""
        scale = max(0.6, min(1.0, self.height() / 1080))
        scale = round(scale * 20) / 20  # passos de 5%: nao re-renderiza a cada pixel
        if scale == self._partner_logo_scale:
            return
        self._partner_logo_scale = scale
        for label, name, base_height in self.partner_logos:
            pixmap = self.load_logo(name, round(base_height * scale))
            if pixmap is not None:
                label.setPixmap(pixmap)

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
        # itec_logo.png = 1.jpg sem o fundo branco; o .jpg fica de reserva
        file_candidates = [
            os.path.join(base_dir, "images", "itec_logo.png"),
            os.path.join(_base_dir(), "images", "itec_logo.png"),
            os.path.join(base_dir, "images", "1.jpg"),
            os.path.join(_base_dir(), "images", "1.jpg"),
        ]

        for path in file_candidates:
            if os.path.exists(path):
                p = QPixmap(path)
                if not p.isNull():
                    return p

        return None

    def load_logo(self, name, height):
        """Carrega images/<name>.svg (vetorial, nitido em qualquer escala de
        tela) ou, se nao houver, images/<name>.png, ja na altura pedida."""
        base_dir = getattr(sys, "_MEIPASS", _base_dir())
        for folder in (base_dir, _base_dir()):
            svg_path = os.path.join(folder, "images", name + ".svg")
            if os.path.exists(svg_path):
                renderer = QSvgRenderer(svg_path)
                if renderer.isValid():
                    # renderiza na resolucao fisica da tela (ex.: 150% de escala)
                    dpr = self.devicePixelRatioF()
                    size = renderer.defaultSize()
                    width = height * size.width() / size.height()
                    pixmap = QPixmap(QSize(round(width * dpr), round(height * dpr)))
                    pixmap.fill(Qt.transparent)
                    painter = QPainter(pixmap)
                    painter.setRenderHint(QPainter.Antialiasing)
                    renderer.render(painter)
                    painter.end()
                    pixmap.setDevicePixelRatio(dpr)
                    return pixmap

            png_path = os.path.join(folder, "images", name + ".png")
            if os.path.exists(png_path):
                p = QPixmap(png_path)
                if not p.isNull():
                    return p.scaledToHeight(height, Qt.SmoothTransformation)

        return None

    def open_main_window(self):
        self.main_window = MainWindow()
        self.main_window.showMaximized()
        self.close()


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
