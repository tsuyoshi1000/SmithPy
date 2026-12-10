# -*- mode: python ; coding: utf-8 -*-

from PyInstaller.utils.hooks import collect_all

numpy_datas, numpy_binaries, numpy_hiddenimports = collect_all('numpy')
skrf_datas, skrf_binaries, skrf_hiddenimports = collect_all('skrf')
pyqtgraph_datas, pyqtgraph_binaries, pyqtgraph_hiddenimports = collect_all('pyqtgraph')

a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=numpy_binaries + skrf_binaries + pyqtgraph_binaries,
    # LICENSE, THIRD_PARTY_NOTICES.md e licenses/ vão junto com o programa:
    # a LGPL-3.0 do PySide6/Qt exige distribuir o texto da licença com as DLLs
    datas=[('manual', 'manual'), ('images', 'images'),
           ('LICENSE', '.'), ('THIRD_PARTY_NOTICES.md', '.'), ('licenses', 'licenses')]
          + numpy_datas + skrf_datas + pyqtgraph_datas,
    hiddenimports=(
        ['PySide6.QtPdf', 'PySide6.QtPdfWidgets', 'PySide6.QtSvg',
         # o matplotlib importa o backend de PDF dinamicamente ao gravar .pdf,
         # e o PyInstaller nao detecta esse import sozinho
         'matplotlib.backends.backend_pdf']
        + numpy_hiddenimports + skrf_hiddenimports + pyqtgraph_hiddenimports
    ),
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        # PySide6 — módulos não utilizados
        'PySide6.QtWebEngineCore', 'PySide6.QtWebEngineWidgets', 'PySide6.QtWebEngineQuick',
        'PySide6.QtQml', 'PySide6.QtQuick', 'PySide6.QtQuickWidgets',
        'PySide6.QtMultimedia', 'PySide6.QtMultimediaWidgets',
        'PySide6.Qt3DCore', 'PySide6.Qt3DRender', 'PySide6.Qt3DInput',
        'PySide6.Qt3DLogic', 'PySide6.Qt3DAnimation', 'PySide6.Qt3DExtras',
        'PySide6.QtNetwork', 'PySide6.QtBluetooth', 'PySide6.QtNfc',
        'PySide6.QtSensors', 'PySide6.QtPositioning', 'PySide6.QtLocation',
        'PySide6.QtSerialPort', 'PySide6.QtTest', 'PySide6.QtDesigner',
        # Matplotlib — backends não utilizados (a exportação usa Agg e PDF;
        # backend_pdf NÃO pode ser excluído, senão salvar em .pdf falha no .exe)
        'matplotlib.backends.backend_tkagg',
        'matplotlib.backends.backend_tk',
        'matplotlib.backends.backend_wxagg',
        'matplotlib.backends.backend_wx',
        'matplotlib.backends.backend_gtk3agg',
        'matplotlib.backends.backend_gtk3cairo',
        'matplotlib.backends.backend_gtk4agg',
        'matplotlib.backends.backend_gtk4cairo',
        'matplotlib.backends.backend_ps',
        'matplotlib.backends.backend_svg',
        'matplotlib.backends.backend_cairo',
        'matplotlib.backends.backend_nbagg',
        'matplotlib.backends.backend_webagg',
        'tkinter',
    ],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

splash = Splash(
    'images/background.png',
    binaries=a.binaries,
    datas=a.datas,
    text_pos=None,
    minify_script=True,
    always_on_top=True,
)

exe = EXE(
    pyz,
    a.scripts,
    splash,
    splash.binaries,
    [],
    exclude_binaries=True,
    name='SmithPy',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='images/app_icon.ico',
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    splash.binaries,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='SmithPy',
)
