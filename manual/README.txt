Coloque aqui os PDFs de ajuda com os nomes exatos esperados pelo programa:

  manual.pdf                  -> tópico "Manual" (gerado a partir de manual/latex/manual.tex)
  ferramentas.pdf              -> tópico "Ferramentas" (Resetar, Ângulo, Apagar, Deslocamento/Zoom, Salvar)
  impedancia_admitancia.pdf   -> tópico "Impedância / Admitância"
  linha_transmissao.pdf       -> tópico "Linha de Transmissão"
  lt_perdas.pdf                -> tópico "Linha de Transmissão com Perdas"
  toco_simples.pdf             -> tópico "Casamento por Toco Simples"
  toco_duplo.pdf                -> tópico "Casamento por Toco Duplo"

Os PDFs são compilados a partir das fontes em manual/latex/ (via latexmk)
e devem ser copiados manualmente para esta pasta após cada atualização.

IMPORTANTE: cada tópico do painel de Ajuda precisa do SEU PRÓPRIO PDF,
contendo apenas o conteúdo daquele tópico — nunca copie o manual.pdf
completo para os outros nomes de arquivo, ou todos os tópicos mostrarão
o mesmo conteúdo (o livro inteiro).

IMPORTANTE 2: manual.tex (livro "Manual") inclui APENAS sobre_o_programa.tex.
Os demais capítulos (impedancia_admitancia, linha_transmissao, lt_perdas,
toco_simples, toco_duplo) NÃO são incluídos no manual.tex — eles só existem
como PDFs individuais via seus wrappers topico_<capitulo>.tex. Isso evita
que o tópico "Manual" mostre cálculos que pertencem aos outros subtópicos.

Estrutura em manual/latex/:
  preamble.tex                    -> pacotes/configurações compartilhadas
                                      por TODOS os documentos (manual.tex
                                      e topico_*.tex)
  topico_preamble.tex             -> override de estilo usado SÓ pelos
                                      topico_*.tex: remove o prefixo
                                      "Capítulo N" do \chapter, já que
                                      cada PDF individual tem um único
                                      capítulo e a numeração não faz sentido
  manual.tex                      -> documento MESTRE (livro "Manual",
                                      atualmente só sobre_o_programa)
  <capitulo>.tex                  -> conteúdo de cada capítulo (\chapter{...}),
                                      sem preâmbulo próprio
  topico_<capitulo>.tex           -> wrapper autônomo de cada capítulo
                                      (\documentclass + \input{preamble} +
                                      \input{topico_preamble} +
                                      \input{<capitulo>}), compilado
                                      separadamente para gerar o PDF
                                      individual daquele tópico

Para adicionar um novo tópico (NÃO incluir em manual.tex):
  1. Crie manual/latex/<novo_capitulo>.tex com o conteúdo (\chapter{...});
  2. Crie manual/latex/topico_<novo_capitulo>.tex (copie um wrapper
     existente e troque o \input do capítulo);
  3. Compile apenas topico_<novo_capitulo>.tex com latexmk;
  4. Copie topico_<novo_capitulo>.pdf -> manual/<novo_capitulo>.pdf;
  5. Adicione a tupla ("Nome do Tópico", "<novo_capitulo>.pdf") em
     HelpDialog.TOPICS, em main.py.
