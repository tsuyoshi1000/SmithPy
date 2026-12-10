# SmithPy

**Carta de Smith interativa para o ensino de linhas de transmissão e casamento de impedâncias.**

O SmithPy foi desenvolvido como Trabalho de Curso (TC) de Engenharia Elétrica na
Universidade Federal do Pará (UFPA), Faculdade de Engenharias Elétrica e
Biomédica (FEEB). É gratuito, em português e de código aberto.

![Imagem exportada pelo SmithPy: painel de entradas e resultados, Carta de Smith e legenda de cores](documentacao_tecnica/figuras/exportacao.png)

## O que o programa faz

- **Impedância e admitância:** plota a carga normalizada, o coeficiente de reflexão Γ,
  o círculo de SWR e o ponto de admitância.
- **Linha de transmissão sem perdas:** comprimento elétrico (ℓ/λ), impedância de
  entrada e posições de tensão máxima e mínima.
- **Linha com perdas:** espiral de Γ(z) ao longo da linha.
- **Casamento por toco simples:** em série ou em paralelo, em curto ou em aberto,
  com as duas soluções.
- **Casamento por toco duplo:** assistente em quatro passos, com a região proibida.
- **Parâmetros escalonados radialmente:** SWR, return loss, perdas e coeficientes
  de transmissão, como nas réguas da carta de papel.
- **Ferramentas:** zoom e deslocamento, leitura de z sob o cursor, medição de
  ângulos e comprimentos, apagar elementos e exportar imagem (PNG, JPEG, TIFF,
  BMP, PDF e SVG) com o painel de resultados e uma legenda de cores.
- **Ajuda integrada:** manual do usuário em PDF, por tópico, dentro do programa.

## Instalação (Windows)

1. Baixe o `SmithPy_Setup.exe` da versão mais recente na página de
   [Releases](https://github.com/tsuyoshi1000/SmithPy/releases/latest).
2. Execute o instalador. Ele não pede permissão de administrador.
3. O Windows pode exibir o aviso "O Windows protegeu o computador", porque o
   instalador não tem assinatura digital. Clique em **Mais informações** e depois
   em **Executar assim mesmo**.

Requisitos: Windows 10 ou 11, 64 bits.

## Executar a partir do código-fonte

Funciona em Windows, Linux e macOS, com Python 3.11:

```bash
python -m venv venv
# Windows:      venv\Scripts\activate
# Linux/macOS:  source venv/bin/activate
pip install -r requirements.txt
python main.py
```

## Gerar o executável e o instalador (Windows)

Execute o `build.bat`. Ele cria o ambiente virtual, instala as dependências, gera o
executável com o PyInstaller (`dist/SmithPy/`) e, se o
[Inno Setup](https://jrsoftware.org/isdl.php) estiver instalado, o instalador
(`installer_output/SmithPy_Setup.exe`).

## Documentação

- **Manual do usuário:** `manual/manual.pdf` e um PDF por tópico em `manual/`.
  As fontes em LaTeX ficam em `manual/latex/`.
- **Documentação técnica:**
  [`documentacao_tecnica/documentacao_tecnica.pdf`](documentacao_tecnica/documentacao_tecnica.pdf)
  explica como o código foi construído: arquitetura, bibliotecas, a matemática
  de cada ferramenta e a referência de todas as funções.

## Organização do código

| Arquivo | Responsabilidade |
|---|---|
| `main.py` | Janelas, painel de controles, validação das entradas e Ajuda |
| `smith_canvas.py` | A Carta de Smith: desenho, ferramentas, zoom e interação |
| `smith_math.py` | Matemática de RF, sem dependência de interface |
| `smith_items.py` | Itens gráficos reutilizáveis e a área de plotagem customizada |
| `smith_export.py` | Exportação da imagem com painel e legenda |

Tecnologias: Python, [PySide6](https://doc.qt.io/qtforpython/) (interface Qt 6),
[PyQtGraph](https://www.pyqtgraph.org) (desenho da carta),
[scikit-rf](https://scikit-rf.org) e NumPy (cálculos) e Matplotlib (exportação).

## Licença

- **Código:** licença [MIT](LICENSE).
- **Manual e documentação técnica:** [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/deed.pt_BR).
- **Bibliotecas de terceiros** incluídas no executável têm licenças próprias,
  descritas em [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). O PySide6 e o
  Qt são usados sob a LGPL-3.0.
- **Logotipos** da UFPA, ITEC, FEEB e GEDAE pertencem às respectivas instituições
  e não são cobertos pela licença MIT.

## Autor

**Tsuyoshi Farias Yoshikawa**, Engenharia Elétrica, Universidade Federal do Pará (UFPA).

Para citar este software em trabalhos acadêmicos, use os dados do arquivo
[`CITATION.cff`](CITATION.cff) (o GitHub mostra o botão "Cite this repository").
