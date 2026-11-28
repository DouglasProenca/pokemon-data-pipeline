# ADR-001 — Modelagem e reconstrução da camada Gold

- Status: Proposto
- Requisitos relacionados: RF-05, RF-06 e RF-07
- Tarefas relacionadas: T-09 e T-10

## 1. Contexto

A camada Silver é publicada no RustFS em arquivos Parquet,
particionados por group_id e data.

Existem múltiplas coleções, cada uma com seus produtos,
preços, PTAX e CDI.

As séries PTAX e CDI podem apresentar datas repetidas
entre coleções. Essas repetições devem ser consolidadas
sem duplicação e sem perda de integridade.

A camada Gold deverá disponibilizar um modelo dimensional
consultável por DuckDB, atendendo aos requisitos de
dashboard e simulação de carteiras.

## 2. Decisões arquiteturais

### 2.1. Fonte de dados

A Gold será construída exclusivamente a partir da Silver
publicada no RustFS.

A descoberta dos group_id será dinâmica. Não haverá
lista fixa de coleções no código.

Novas coleções publicadas na Silver deverão ser
incorporadas automaticamente em uma reconstrução.

### 2.2. Armazenamento

O banco DuckDB será persistido em:

data/gold/pokemon.duckdb

As tabelas da Gold também serão exportadas em Parquet
para:

data/gold/parquet/

A camada Gold será derivada e poderá ser reconstruída
integralmente a partir da Silver.

### 2.3. Modelo dimensional

Serão criadas as seguintes tabelas:

- dim_colecao
- dim_produto
- dim_data
- dim_acabamento
- fato_preco_diario
- fato_cambio_diario

Chaves e granularidade:

- dim_colecao: uma linha por group_id.
- dim_produto: uma linha por combinação
  de group_id e product_id.
- dim_data: uma linha por dia do calendário.
- dim_acabamento: uma linha por acabamento.
- fato_preco_diario: uma linha por data,
  group_id, product_id e acabamento.
- fato_cambio_diario: uma linha por dia do calendário.

A identificação de produtos sempre considerará
group_id junto com product_id, pois product_id
isoladamente não garante unicidade entre coleções.

### 2.4. Consolidação de PTAX e CDI

Os arquivos de câmbio e CDI de todas as coleções
serão considerados.

Para uma mesma data:

- Valores idênticos serão consolidados em uma única
  observação.
- Valores divergentes provocarão erro na construção
  da Gold.
- Não será escolhido arbitrariamente um valor
  entre fontes conflitantes.

A consolidação deverá preservar a rastreabilidade
das chaves RAW de origem.

### 2.5. Conversão cambial

Os preços originais em USD serão preservados.

A conversão para BRL utilizará a PTAX de fechamento
mais recente cuja data seja menor ou igual à data
do preço.

A implementação utilizará uma junção temporal
equivalente a ASOF JOIN, com direção backward.

A cotação de venda será adotada como referência
para converter os preços de mercado de USD para BRL.

A data da PTAX efetivamente utilizada será
armazenada para permitir auditoria.

Na ausência de cotação anterior ou coincidente,
o valor convertido em BRL permanecerá nulo.
Nunca será utilizada cotação futura.

### 2.6. Fato cambial diário

A fato_cambio_diario terá uma linha por dia do
calendário no período histórico dos preços.

A última PTAX disponível será carregada para os
dias seguintes até uma nova observação.

A taxa CDI será a observada na data. Nos dias
sem observação CDI, a taxa diária será zero,
conforme regra do projeto.

A data de origem da PTAX e a origem dos indicadores
deverão ser preservadas para rastreabilidade.

### 2.7. Idempotência

A Gold não será alimentada por append incremental
sem controle.

Cada execução reconstruirá o resultado integralmente
a partir da Silver.

A publicação local ocorrerá somente após a construção
e validação bem-sucedidas, evitando deixar uma Gold
parcial em caso de falha.

Reexecutar o processo com as mesmas entradas deverá
produzir os mesmos registros, sem duplicidade.

## 3. Alternativas consideradas

### 3.1. Manter apenas arquivos Parquet

Não adotada como única solução, pois DuckDB facilita
consultas analíticas e construção do dashboard.

### 3.2. Criar uma tabela por coleção

Não adotada, pois dificulta comparações entre coleções
e a incorporação de novos group_id.

### 3.3. Concatenar PTAX e CDI sem validação

Não adotada, pois criaria duplicidades e poderia
ocultar divergências entre fontes.

### 3.4. Utilizar a cotação mais próxima, independentemente
da direção temporal

Não adotada, pois poderia utilizar informação futura
em datas históricas.

## 4. Consequências

- Novas coleções serão incorporadas dinamicamente.
- Produtos de coleções diferentes não serão confundidos.
- Indicadores repetidos serão consolidados por data.
- Divergências nas séries interromperão a construção.
- Os preços estarão disponíveis em USD e BRL.
- A conversão cambial será temporalmente rastreável.
- A Gold poderá ser reconstruída de forma idempotente.

## 5. Critérios de validação

- Não existem produtos duplicados pela chave composta.
- Não existem preços duplicados pela granularidade definida.
- Todo preço possui produto correspondente.
- PTAX e CDI não possuem datas conflitantes.
- Nenhum preço utiliza PTAX posterior à sua data.
- Preços sem PTAX aplicável não recebem conversão artificial.
- A execução repetida não duplica registros.
- As seis tabelas do modelo dimensional são geradas.
