# T3 · SIASUS em Ijuí

Projeto da disciplina que usa MySQL para consultar a produção ambulatorial dos estabelecimentos de Ijuí e um notebook Python para calcular indicadores e fazer gráficos.

## Arquivos da entrega

- `sql/` contém os dez scripts originais usados no trabalho e as tabelas auxiliares fornecidas.
- [Encontro_3_RESPOSTAS.ipynb](Encontro_3_SIASUS_Simplificado%20plotagem.ipynb) contém o código Python, as cinco atividades, os gráficos e as interpretações.

## Fonte e Periodo

A fonte é o [DATASUS — Transferência de Arquivos](https://datasus.saude.gov.br/transferencia-de-arquivos/).
O arquivo de origem é `PARS2608.dbc`, da produção ambulatorial do SIA/SUS do Rio Grande do Sul.

Para repetir a carga:
1. Baixe o `PARS2608.dbc` e converta-o para `PARS.dbf` com o TabWin. 
2. Salve o arquivo convertido na pasta local `dados/`, como `dados/PARS.dbf`.
3. Exporte o DBF para CSV e use esse CSV na carga do MySQL.
4. Os dados de referência de estabelecimentos, procedimentos, ocupações, diagnósticos, municípios e microrregiões vieram dos scripts fornecidos para a atividade.

## Como executar

### Se o banco das aulas já estiver pronto

1. No MySQL Workbench, selecione o banco `dbsia2`. Rode `SELECT COUNT(*) FROM dbsia2.pa_ijui;` para verificar se a view retorna registros.
2. Abra o notebook no Jupyter ou no VS Code com suporte a notebooks. Use as células de instalação do próprio notebook caso faltem pacotes. Ele usa Pandas, MySQL Connector, Matplotlib, Seaborn, Plotly e nbformat.
3. Execute as células de cima para baixo. A conexão usa MySQL em `localhost:3306`. Informe usuário e senha quando a célula solicitar. Ao abrir o arquivo, também é possível consultar as saídas salvas pelo grupo.

### Se for reconstruir o banco em outro ambiente

1. Use um MySQL de trabalho para a atividade. Abra `criação banco pars.sql` e execute os trechos de criação e seleção do banco `dbsia2` e de criação da tabela de produção. Confira os trechos antes de executar.
2. Repita a conversão do Encontro 1. Converta o DBC para DBF com o TabWin, exporte para CSV e carregue os registros na tabela de produção. Se usou `LOAD DATA INFILE`, ajuste o caminho para o seu CSV e confira o separador, o cabeçalho e a ordem dos campos conforme a exportação.
3. Importe os scripts auxiliares no `dbsia2` e rode `Dim-tempo.sql` para criar a tabela de tempo. Os auxiliares de microrregião podem ser carregados junto com os cadastros.
4. Confira os nomes das tabelas no seu MySQL antes de executar a criação da view em `View.sql`. A view consulta `pars`, `procedimentos` e `cid`, enquanto os scripts originais criam `pars2608`, `TB_SIGTAW` e `S_CID`. Numa instalação nova, se houver diferença, use os nomes que a view espera nas tabelas locais. Confira, também, maiúsculas e minúsculas nos nomes de `CADGERRS`, `CBO` e `DIMTEMPO`, conforme seu MySQL. Se a view ainda não existir, comece pelo trecho `CREATE OR REPLACE VIEW`.
5. No final de `View.sql` estão as consultas que contam as linhas e mostram uma amostra. Depois execute o notebook pela sequência acima.

## Link da entrega

https://github.com/rodrigobragagnolo-creator/Analise_de_dados_SIASUS

## Dados Baixados

https://github.com/rodrigobragagnolo-creator/Analise_de_dados_SIASUS/releases/tag/DADOS_SUS
