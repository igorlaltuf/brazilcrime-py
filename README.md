# brazilcrime <img src="https://raw.githubusercontent.com/igorlaltuf/brazilcrime-py/main/docs/logo.png" align="right" height="139" alt="Logo do brazilcrime" />

[![Licença: MIT](https://img.shields.io/pypi/l/brazilcrime)](https://github.com/igorlaltuf/brazilcrime-py/blob/main/LICENSE)
[![PyPI](https://img.shields.io/pypi/v/brazilcrime)](https://pypi.org/project/brazilcrime/)
[![Python](https://img.shields.io/pypi/pyversions/brazilcrime)](https://pypi.org/project/brazilcrime/)
[![Downloads por mês](https://static.pepy.tech/badge/brazilcrime/month)](https://pepy.tech/projects/brazilcrime)
[![Downloads](https://static.pepy.tech/badge/brazilcrime)](https://pepy.tech/projects/brazilcrime)
[![CI](https://github.com/igorlaltuf/brazilcrime-py/actions/workflows/ci.yaml/badge.svg)](https://github.com/igorlaltuf/brazilcrime-py/actions/workflows/ci.yaml)

O `brazilcrime` dá acesso, em Python, aos dados de segurança pública do Sinesp
VDE (Validador de Dados Estatísticos), publicados pelo Ministério da Justiça e
Segurança Pública, por unidade da federação e, para parte dos indicadores, por
município.

É a versão em Python do pacote R
[BrazilCrime](https://github.com/GiovanniVargette/BrazilCrime). As duas leem as
mesmas cópias datadas da base e aplicam as mesmas regras: a mesma consulta com o
mesmo `data_version` dá o mesmo resultado em R e em Python (os testes comparam
os dois).

Além de reunir as planilhas anuais do Ministério em uma única tabela, a
biblioteca:

- identifica os municípios pelo **código do IBGE**;
- traz um **dicionário** com a unidade de contagem, a coluna em que a contagem
  está e o nível territorial de cada indicador;
- informa, em cada linha, se o dado é municipal ou um total estadual;
- registra a **cobertura** de cada série por UF e avisa quando a consulta inclui
  séries incompletas;
- guarda **versões datadas** da base, para que uma análise possa ser refeita
  com os mesmos dados;
- reúne as **notas metodológicas** dos estados e avisa quando uma delas afeta a
  série consultada;
- calcula **taxas por 100 mil habitantes**, inclusive por sexo, e as **mortes
  violentas intencionais** (MVI).

## Instalação

```bash
pip install brazilcrime
```

Versão de desenvolvimento:

```bash
pip install git+https://github.com/igorlaltuf/brazilcrime-py
```

Requer Python 3.11 ou mais recente. As dependências são `pandas`, `pyarrow` e
`platformdirs`.

## De onde vêm os dados

`get_sinesp_vde_data()` **não consulta o site do Ministério**: lê uma cópia
datada da base. Todo mês, um job do GitHub Actions do pacote R baixa as
planilhas do Ministério e, se elas mudaram, publica uma cópia nova como
[release do repositório BrazilCrime](https://github.com/GiovanniVargette/BrazilCrime/releases),
com a etiqueta `dados-AAAA-MM-DD`. Cada release traz um arquivo Parquet por ano,
a população em Parquet e os metadados em JSON, os mesmos arquivos lidos pelo
pacote R.

A cópia não vem com a biblioteca: é baixada na primeira consulta (cerca de 4 MB
para todos os anos; só os anos pedidos são baixados) e fica guardada no
computador (`sinesp_vde_cache()` lista e apaga as cópias; a pasta pode ser
trocada com a variável de ambiente `BRAZILCRIME_CACHE_DIR`).

```python
import brazilcrime as bc

info = bc.sinesp_vde_info()
info["versao"]  # versão da cópia, por exemplo "dados-2026-12-16"
info["extraido_em"]  # data em que as planilhas foram baixadas
info["periodo_fim"]  # último mês coberto
info["cobertura"]  # primeiro e último mês com dado de cada série
info["arquivos"]  # endereço e hash de cada planilha anual
```

### Reprodutibilidade

Por padrão (`data_version="latest"`), a função usa a cópia mais recente. Para
refazer uma análise com os mesmos dados, registre a versão informada na
mensagem da consulta e passe-a em `data_version`. A versão fixa as contagens e
a população usada nas taxas:

```python
dados = bc.get_sinesp_vde_data(state="PE", data_version="dados-2026-12-16")
```

### Sem internet

Sem conexão, a função usa a cópia mais recente já baixada; se não houver
nenhuma, devolve `None` com uma mensagem. Uma amostra com os dados do Acre
acompanha a biblioteca e funciona sem internet:

```python
ac = bc.get_sinesp_vde_data(state="AC", data_version="amostra")
```

### Mensagens

As funções informam a versão da base, as séries incompletas e as notas
metodológicas que valem para a consulta. As mensagens saem no logger
`"brazilcrime"` (na saída de erro). Para silenciá-las:

```python
import logging

logging.getLogger("brazilcrime").setLevel(logging.WARNING)
```

## Uso

Homicídios dolosos em três estados, por mês:

```python
dados = bc.get_sinesp_vde_data(
    state=["RJ", "SP", "MG"],
    typology="Homicídio doloso",
    year=[2018, 2019],
)
```

Os nomes são comparados sem diferenciar maiúsculas e acentos, e um valor que não
existe na base gera erro em vez de um resultado vazio.

Dados anuais de um município, pelo nome ou pelo código do IBGE:

```python
recife = bc.get_sinesp_vde_data(
    city=2611606,
    typology="Homicídio doloso",
    granularity="year",
)
```

Com `granularity="year"`, a coluna `n_meses` informa quantos meses compõem cada
ano; valores abaixo de 12 indicam ano incompleto.

### Qual coluna usar

Cada indicador é contado em uma unidade e guarda a contagem em uma coluna
diferente da fonte (`total_vitima`, `total` ou `total_peso`). A coluna `valor`
traz sempre a contagem que vale para o indicador da linha, e `unidade` diz o que
está sendo contado. O dicionário lista todos os indicadores:

```python
bc.sinesp_vde_dicionario()
```

### Dados municipais e estaduais

Só parte dos indicadores tem desagregação por município: homicídio doloso,
feminicídio, latrocínio, lesão corporal seguida de morte, suicídio, tentativas
de homicídio e de feminicídio, mortes no trânsito, mortes a esclarecer e
mandados de prisão cumpridos. Os demais (roubos, furtos, estupro, mortes por
intervenção de agente do Estado, apreensões, pessoas desaparecidas, bombeiros)
existem apenas como total estadual.

```python
dic = bc.sinesp_vde_dicionario()
dic[dic["nivel_territorial"] == "municipio"]
```

No resultado, a coluna `nivel_territorial` vale `"municipio"`, `"uf"` (total
estadual de indicador sem desagregação municipal) ou `"municipio nao informado"`
(registros de indicador municipal sem município identificado, que precisam ser
somados para obter o total do estado).

### Taxas por 100 mil habitantes

O argumento `pop_source` acrescenta as colunas `populacao`, `pop_ano` e
`taxa_100mil`:

```python
recife = bc.get_sinesp_vde_data(
    state="PE",
    city="Recife",
    typology="Homicídio doloso",
    granularity="year",
    pop_source="datasus",
)
```

A população faz parte de cada versão da base e pode ser consultada com
`sinesp_vde_pop()`. Há duas fontes:

- `"datasus"` (recomendada para séries): estimativas municipais revisadas pelo
  Ministério da Saúde (Ripsa) depois do Censo 2022, compatíveis com as projeções
  do IBGE. A série não tem quebra em 2022.
- `"ibge"`: estimativas oficiais do IBGE (as enviadas ao TCU) e a contagem do
  Censo em 2022. O total do país cai de 213,3 milhões em 2021 para 203,1 milhões
  em 2022, quando o Censo substituiu as estimativas, e não há estimativa de
  2023.

Regras da junção:

- linhas municipais usam a população do município (pelo `cod_ibge`); linhas de
  UF e das polícias federais usam a da UF;
- linhas de município não informado ficam sem população;
- cada ano usa a população do próprio ano; se a fonte não tem esse ano (2023 no
  IBGE, o ano mais recente no DataSUS), usa o ano anterior mais recente,
  indicado em `pop_ano`;
- dados mensais usam a população do ano, então a taxa mensal não é anualizada;
- a taxa herda a unidade do indicador (vítimas, ocorrências, kg...).

Com `"datasus"`, que traz população por sexo, o resultado também tem
`taxa_feminina_100mil` e `taxa_masculina_100mil` (vítimas por 100 mil mulheres
e por 100 mil homens). O IBGE não publica estimativas municipais por sexo, e
essas colunas ficam vazias.

Para a taxa de um estado a partir de indicadores municipais, some todas as
linhas do estado, inclusive as de município não informado, e divida pela
população da UF em `sinesp_vde_pop()`.

### Mortes violentas intencionais

`get_sinesp_vde_mvi()` soma os indicadores que compõem as mortes violentas
intencionais (MVI), como no Anuário Brasileiro de Segurança Pública: homicídio
doloso, feminicídio, latrocínio, lesão corporal seguida de morte e morte por
intervenção de agente do Estado, com registros das polícias estaduais.

```python
mvi = bc.get_sinesp_vde_mvi(year=2023, pop_source="datasus")
cvli_pe = bc.get_sinesp_vde_mvi(state="PE", level="municipio", year=2023)
```

As mortes por intervenção de agente do Estado só existem por UF; por município,
a função devolve o CVLI (a mesma soma, sem elas). Um mês em que algum
componente não tem dado fica sem total, e na agregação anual `n_meses` conta os
meses somados.

### Mapas

A biblioteca não traz geometrias. Para mapas, junte o resultado às malhas do
[geobr](https://github.com/ipeaGIT/geobr) pelo código do IBGE:

```python
import geobr

cvli = bc.get_sinesp_vde_mvi(
    state="PE", level="municipio", year=2023, pop_source="datasus"
)
mapa = geobr.read_municipality(code_muni="PE", year=2022)
mapa = mapa.merge(cvli, left_on="code_muni", right_on="cod_ibge", how="left")
mapa.plot(column="taxa_100mil", legend=True)
```

## Cuidados de uso

A biblioteca não harmoniza a fonte. Antes de comparar estados ou períodos:

- **As séries não começam no mesmo mês em todos os estados** e algumas têm meses
  sem dado. `sinesp_vde_info()["cobertura"]` mostra o primeiro e o último mês
  com dado por UF e indicador, e a função avisa quando a consulta inclui séries
  incompletas (as linhas afetadas ficam em `df.attrs["cobertura"]`).
- **`abrangencia` separa os registros** das polícias estaduais dos da Polícia
  Federal e da Polícia Rodoviária Federal. Filtre ou some conforme a análise.
- **Desagregações**: `arma`, `agente` e `faixa_etaria` só são preenchidas para
  alguns indicadores, e nesses casos cada mês tem várias linhas.
- **Zero nem sempre é zero.** Alguns estados declaram indisponíveis períodos que
  a fonte grava como zero (feminicídio em MT até 2018, por exemplo). A
  biblioteca troca esses zeros por valores ausentes, lista os casos em
  `sinesp_vde_notas()` e avisa quando aparecem (`df.attrs["notas"]`).
- **As definições e a data de contagem variam entre estados** (data do fato ou
  do registro). `sinesp_vde_notas()` resume o que dez estados informam; para os
  demais não há nota publicada. O texto completo está nas
  [notas metodológicas dos gestores estaduais](https://www.gov.br/mj/pt-br/assuntos/sua-seguranca/seguranca-publica/estatistica/dados-nacionais-1/base-de-dados-e-notas-metodologicas-dos-gestores-estaduais-sinesp-vde-2022-e-2023)
  na página do Ministério.

## Diferenças em relação ao pacote R

- Os resultados são `pandas.DataFrame`; os atributos `cobertura`, `notas` e
  `pop_fonte` ficam em `df.attrs`.
- O dicionário e as notas são funções: `sinesp_vde_dicionario()` e
  `sinesp_vde_notas()`.
- Não há `br_crime_predict()`: os modelos ARIMA do Python não reproduzem os do
  pacote `forecast` do R.

## Desenvolvimento

```bash
uv sync
uv run pytest                                  # testes sem internet
BRAZILCRIME_TESTES_ONLINE=1 uv run pytest      # inclui a base completa
```

Os testes de paridade (`tests/test_paridade.py`) rodam as consultas de
`tests/referencia/consultas.json` e comparam com os resultados do pacote R,
gerados por `tests/referencia/gerar_referencia.R`. Quando uma regra mudar no
pacote R, gere as referências de novo e ajuste o código até os testes passarem.
A amostra do Acre é gerada por `scripts/gerar_amostra.py`.

## Agradecimentos

Marcelo Justus agradece ao CNPq pela Bolsa de Produtividade em Pesquisa
(processo nº 312685/2021-1), que viabilizou a realização deste trabalho.
Giovanni agradece ao CNPq pelas Bolsas de Iniciação Científica recebidas de 2023
a 2025, fundamentais para sua participação neste projeto.

## Licença

MIT, como o pacote R.
