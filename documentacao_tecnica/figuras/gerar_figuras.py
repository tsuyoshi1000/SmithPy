"""Gera figuras da Carta de Smith para a documentacao tecnica, usando o
proprio codigo do projeto (sem modifica-lo). Uso:
    python gerar_figuras.py <pasta_do_projeto> <pasta_de_saida>
"""
import os
import sys

proj, out_dir = sys.argv[1], sys.argv[2]
sys.path.insert(0, proj)
os.makedirs(out_dir, exist_ok=True)

import numpy as np
from PIL import Image
from PySide6.QtWidgets import QApplication

app = QApplication(sys.argv)

from smith_canvas import SmithChartView
from smith_export import _export_chart, _qimage_to_rgba
import main as app_main


def save_chart(view, name, width=2000):
    app.processEvents()
    plot_item = view.getPlotItem()
    scale = width / plot_item.sceneBoundingRect().width()
    rgba = _qimage_to_rgba(_export_chart(plot_item, scale))
    Image.fromarray(rgba.astype(np.uint8), "RGBA").convert("RGB").save(
        os.path.join(out_dir, name), optimize=True)
    print("ok", name)


def new_view():
    v = SmithChartView()
    v.resize(900, 1000)
    v.show()
    app.processEvents()
    return v


# 1) carta vazia
v = new_view()
save_chart(v, "carta_vazia.png")

# 2) Zc + Gamma + SWR + Yc + Zent  (Z0=100, ZL=40+j30, l/lambda=0.1)
v.plot_impedance(100, 40, 30)
v.advance()
v.plot_swr()
v.plot_admittance()
v.plot_z_ent(0.1)
save_chart(v, "impedancia_zent.png")

# 3) espiral com perdas
v.draw_chart()
v.plot_impedance(100, 40, 30)
v.plot_lossy_reflection(1.0, 0.2, 10.0)
save_chart(v, "lt_perdas.png")

# 4) toco simples paralelo em curto
v.draw_chart()
v.plot_impedance(100, 40, 30)
v.plot_swr()
v.plot_admittance()
v.plot_toco_parallel_short()
save_chart(v, "toco_simples.png")
print("toco:", v._res_toco)

# 5) toco duplo, passos 1 e 4 (Y0=50, YL=40+j25, d1=0, d2=0.4 -> igual aos defaults da GUI)
yL = complex(40, 25) / 50
for step in (1, 4):
    v.draw_chart()
    v.plot_double_stub_step(step, yL, 0.0, 0.4)
    save_chart(v, f"toco_duplo_p{step}.png")
print("ds:", v._ds_step_text)

# 6) ferramenta de angulo + Parametros (retas verticais)
v.draw_chart()
v.plot_impedance(100, 40, 30)
v.set_vertical_tool_enabled(True)
v.plot_swr()
v.set_angle_tool_enabled(True)
save_chart(v, "ferramentas.png")
v.close()

# 7) janela principal inteira
mw = app_main.MainWindow()
mw.resize(1500, 950)
mw.show()
app.processEvents()
mw.plot()
mw.advance()
mw.swr()
app.processEvents()
mw.grab().save(os.path.join(out_dir, "janela_principal.png"))
print("ok janela_principal.png")

# 8) imagem gerada pelo botao Salvar (painel + carta + legenda de cores)
import smith_export
mw.yc()
mw.l_lambda_input.setText("0.1")
mw.z_ent()
mw.toco_combo_mode.setCurrentText("Em Paralelo")
mw.casar_toco()
app.processEvents()
tmp = os.path.join(out_dir, "_exportacao_tmp.png")
smith_export._save_raster_or_pdf(mw.canvas, mw._export_panel(), tmp, ".png")
img = Image.open(tmp).convert("RGB")
img.resize((2400, round(img.height * 2400 / img.width)), Image.LANCZOS).save(
    os.path.join(out_dir, "exportacao.png"), optimize=True)
os.remove(tmp)
print("ok exportacao.png")

sw = app_main.StartWindow()
sw.resize(1366, 768)
sw.show()
app.processEvents()
sw.grab().save(os.path.join(out_dir, "tela_inicial.png"))
print("ok tela_inicial.png")
