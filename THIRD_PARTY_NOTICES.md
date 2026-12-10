# Avisos de software de terceiros

O código do SmithPy é distribuído sob a licença MIT (arquivo `LICENSE`). O
executável e o instalador, porém, incluem bibliotecas de terceiros, cada uma
com a sua própria licença, listadas abaixo com a versão empacotada.

## Qt for Python (PySide6) e Qt 6

| Componente | Versão | Licença |
|---|---|---|
| PySide6 (Essentials e Addons) | 6.11.1 | LGPL-3.0-only (também disponível sob GPL-2.0/GPL-3.0 ou licença comercial) |
| Shiboken6 | 6.11.1 | LGPL-3.0-only (idem) |
| Bibliotecas Qt 6 incluídas no PySide6 | 6.11.1 | LGPL-3.0-only (idem) |

O SmithPy usa o PySide6 e o Qt sob os termos da **GNU Lesser General Public
License, versão 3** (LGPL-3.0). O texto completo está em
`licenses/LGPL-3.0.txt`, que complementa a GNU General Public License, versão 3,
em `licenses/GPL-3.0.txt`.

Conforme a LGPL-3.0:

- O PySide6 e o Qt **não foram modificados**. O código-fonte dessas bibliotecas
  está disponível em <https://download.qt.io/official_releases/QtForPython/> e
  <https://code.qt.io/>.
- As bibliotecas são distribuídas como arquivos separados (DLLs e módulos
  `.pyd` na pasta `_internal/` da instalação), e não embutidas no executável.
  O usuário pode substituí-las por versões modificadas ou compatíveis.
- O código-fonte do próprio SmithPy está disponível no repositório do projeto,
  o que permite reconstruir o programa com outra versão do PySide6.

Qt é marca registrada de The Qt Company Ltd.

## Bibliotecas científicas e de gráficos

| Biblioteca | Versão | Licença | Site |
|---|---|---|---|
| PyQtGraph | 0.14.0 | MIT | <https://www.pyqtgraph.org> |
| scikit-rf | 2.0.1 | BSD-3-Clause | <https://scikit-rf.org> |
| NumPy | 2.4.6 | BSD-3-Clause (com componentes 0BSD, MIT, Zlib e CC0-1.0) | <https://numpy.org> |
| SciPy | 1.17.1 | BSD-3-Clause | <https://scipy.org> |
| Matplotlib | 3.11.0 | Matplotlib License (baseada na PSF License) | <https://matplotlib.org> |
| pandas | 3.0.3 | BSD-3-Clause | <https://pandas.pydata.org> |
| Pillow | 12.3.0 | MIT-CMU (HPND) | <https://python-pillow.org> |

## Dependências indiretas

| Biblioteca | Versão | Licença |
|---|---|---|
| contourpy | 1.3.3 | BSD-3-Clause |
| kiwisolver | 1.5.0 | BSD-3-Clause |
| cycler | 0.12.1 | BSD-3-Clause |
| fonttools | 4.63.0 | MIT |
| pyparsing | 3.3.2 | MIT |
| packaging | 26.2 | Apache-2.0 ou BSD-2-Clause |
| python-dateutil | 2.9.0.post0 | Apache-2.0 ou BSD-3-Clause |
| six | 1.17.0 | MIT |
| tzdata | 2026.2 | Apache-2.0 |
| typing_extensions | 4.16.0 | PSF-2.0 |

## Python

O executável inclui o interpretador **Python 3.11.9**, distribuído sob a
Python Software Foundation License (PSF-2.0): <https://docs.python.org/3/license.html>.

## Ferramentas de empacotamento

O executável é gerado com o **PyInstaller**, sob a GPL-2.0 com exceção para o
bootloader, que permite distribuir programas empacotados sob qualquer licença.
O instalador é gerado com o **Inno Setup** (licença própria, gratuita). Nenhuma
das duas ferramentas impõe a sua licença ao SmithPy.

## Marcas e logotipos

Os logotipos da Universidade Federal do Pará (UFPA), do Instituto de Tecnologia
(ITEC), da Faculdade de Engenharias Elétrica e Biomédica (FEEB), do Grupo de
Estudos e Desenvolvimento de Alternativas Energéticas (GEDAE) e o logotipo do
Python, presentes na pasta `images/`, pertencem aos seus respectivos titulares
e **não** são cobertos pela licença MIT. Versões modificadas do SmithPy não
devem usá-los de forma a sugerir vínculo ou endosso dessas instituições.
