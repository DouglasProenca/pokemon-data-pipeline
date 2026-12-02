# Pokémon TCG Data Pipeline

Pipeline de engenharia de dados para coletar preços de cartas e produtos selados do Pokémon TCG, armazenar dados brutos no RustFS, transformar os dados em Parquet (Silver), consolidar indicadores e gerar um modelo dimensional em DuckDB (Gold). O projeto também disponibiliza um dashboard analítico e uma simulação de cinco estratégias de carteira.

## Coleção do projeto

| Campo | Valor |
|---|---|
| Coleção | ME01 — Mega Evolution |
| Sigla | MEG |
| TCGplayer Group ID | `24380` |
| Bucket da turma | `tcg` |

Os dados são armazenados no bucket RustFS da turma, usando os prefixos definidos pelo contrato do projeto. As credenciais são individuais e devem ser obtidas com o professor.

## Arquitetura

```text
TCGCSV ------------------+
                         +--> RAW (RustFS) --> Silver (Parquet) --> Gold (DuckDB)
Banco Central (PTAX/CDI)-+                                           |
                                                                     +--> Dashboard Streamlit
                                                                     +--> Simulação de carteiras
                                                                             |
                                                                             +--> Parquet publicado no RustFS
```

- **RAW:** respostas originais das fontes, armazenadas de forma imutável no RustFS.
- **Silver:** dados tipados e tratados em Parquet, mantendo a rastreabilidade para os arquivos RAW.
- **Gold:** dimensões e fatos consolidados em DuckDB e Parquet.
- **Dashboard:** análise de valorização, selados versus cartas, coleções, raridade, risco e retorno e carteiras.
- **Carteiras:** simulação das estratégias `selado`, `cesta_raras`, `propria`, `dolar` e `cdi`.

## Requisitos

- Git
- Python 3.11 ou superior (o projeto foi testado com Python 3.13.17)
- Acesso às credenciais do RustFS da turma para ler e publicar dados

**Docker não é necessário para executar esta versão do projeto.** A execução é feita diretamente com Python e o ambiente virtual.

## Configuração do ambiente

Clone o repositório e entre na pasta do projeto:

```bash
git clone <URL_DO_REPOSITORIO>
cd pokemon-data-pipeline
```

Crie e ative um ambiente virtual:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

Crie um arquivo `.env` na raiz do projeto com as credenciais fornecidas pelo professor. Exemplo de estrutura (substitua os valores de exemplo; não use credenciais de outra pessoa):

```dotenv
S3_ENDPOINT=<endpoint-rustfs-fornecido-pelo-professor>
S3_BUCKET=tcg
S3_ACCESS_KEY=<sua-access-key>
S3_SECRET_KEY=<sua-secret-key>
S3_REGION=us-east-1
TCG_GROUP_ID=24380
```

O arquivo `.env` contém credenciais e **não deve ser enviado ao GitHub**. Não compartilhe seu conteúdo em logs, prints ou mensagens.

## Executar o pipeline

### Coleta diária

O orquestrador executa a coleta TCGCSV e a coleta de indicadores do Banco Central:

```bash
python -m scripts.coletar_diario
```

Também é possível executar cada coletor separadamente:

```bash
python -m scripts.coletar_tcgcsv
python -m scripts.coletar_bcb
```

O coletor TCGCSV verifica se a fonte publicou a atualização esperada. Se a atualização ainda não estiver disponível, a coleta é interrompida para evitar registrar preços antigos com uma data incorreta. A disponibilidade dos dados depende da publicação da fonte externa.

### Reconstruir a Silver a partir do RAW

```bash
python -m src.lakehouse.reprocessar
```

Esse comando reconstrói a prévia local em `data/silver_preview`, usando os arquivos RAW disponíveis no RustFS. Ele não publica automaticamente a Silver remota.

### Publicar a Silver no RustFS

Primeiro, faça uma simulação sem enviar arquivos:

```bash
python -m scripts.publicar_silver
```

Depois de conferir os caminhos e o grupo, autorize a publicação:

```bash
python -m scripts.publicar_silver --publicar
```

O publicador valida os caminhos, envia os Parquets para o prefixo `silver/` e verifica o conteúdo enviado por SHA-256.

### Construir a Gold

```bash
python -m src.gold.construir_gold
```

A construção lê a Silver publicada no RustFS e gera/atualiza localmente:

- `data/gold/pokemon.duckdb`
- `data/gold/parquet/`

A Gold aplica a consolidação de PTAX e CDI e associa a cotação aplicável aos preços sem utilizar informação futura.

## Recuperar o resultado oficial das carteiras

A simulação do grupo MEG (`24380`) foi publicada no RustFS no caminho:

```text
Bucket: tcg
Chave: gold_turma/carteira/group_id=24380/carteira.parquet
```

Para que a sexta aba do dashboard carregue esse resultado em uma instalação nova, baixe o Parquet publicado para o caminho local esperado. Com o `.env` configurado, execute:

```bash
python - <<'PY'
import hashlib
import os
from pathlib import Path

import boto3
from botocore.config import Config
from dotenv import load_dotenv

load_dotenv(Path('.env').resolve())

bucket = os.getenv('S3_BUCKET', 'tcg')
chave = 'gold_turma/carteira/group_id=24380/carteira.parquet'
destino = Path('data/gold/portfolios/group_id=24380/carteira.parquet')

s3 = boto3.client(
    's3',
    endpoint_url=os.getenv('S3_ENDPOINT'),
    aws_access_key_id=os.getenv('S3_ACCESS_KEY'),
    aws_secret_access_key=os.getenv('S3_SECRET_KEY'),
    region_name=os.getenv('S3_REGION', 'us-east-1'),
    config=Config(
        signature_version='s3v4',
        s3={'addressing_style': 'path'},
    ),
)

resposta = s3.get_object(Bucket=bucket, Key=chave)
conteudo = resposta['Body'].read()
hash_esperado = 'd9ec8ea96734eb3bc10f3cd9b567d8750e5139d7d6187a42221d339542b9dd6d'
hash_obtido = hashlib.sha256(conteudo).hexdigest()

if hash_obtido != hash_esperado:
    raise RuntimeError('SHA-256 do Parquet remoto diferente do artefato validado.')

destino.parent.mkdir(parents=True, exist_ok=True)
destino.write_bytes(conteudo)

print('Parquet baixado e validado:', destino)
print('Tamanho:', len(conteudo), 'bytes')
print('SHA-256:', hash_obtido)
PY
```

O arquivo publicado contém 55 linhas, para as cinco estratégias, no período de 17/11/2026 a 27/11/2026. Seu contrato contém as colunas `data`, `group_id`, `carteira`, `valor_brl`, `retorno_acumulado` e `taxa_venda`.

## Executar o dashboard

Depois de construir a Gold e recuperar o Parquet das carteiras, inicie o Streamlit pela raiz do repositório:

```bash
PYTHONPATH="$PWD" python -m streamlit run dashboard/app.py
```

Abra no navegador:

```text
http://localhost:8501
```

O dashboard possui seis abas:

1. Valorização
2. Selados x cartas
3. Coleções
4. Raridade
5. Risco x retorno
6. Carteiras

A aba **Carteiras** apresenta os resultados publicados para a coleção MEG. Para outras coleções, a aplicação informa que a simulação não está disponível.

## Testes

Com o ambiente virtual ativado:

```bash
python -m pytest -v
```

A suíte foi executada com sucesso no ambiente Python 3.13.17: **48 testes aprovados**.

Também é possível validar a sintaxe do dashboard:

```bash
python -m py_compile dashboard/app.py
```

## Automação diária no GitHub Actions

O workflow de coleta diária está em:

```text
.github/workflows/coleta-diaria.yml
```

Ele pode ser executado pelo agendamento configurado no workflow ou manualmente pela aba **Actions** do GitHub, selecionando o workflow de coleta e a branch `main`. As credenciais do RustFS usadas pela automação devem estar configuradas nos Secrets do repositório, com os nomes esperados pelo workflow.

A coleta depende da disponibilidade das atualizações do TCGCSV. Uma execução pode registrar falha de coleta de preços quando a fonte ainda não publicou a atualização do dia; nesse caso, o pipeline não deve atribuir dados de outra data à coleta que falhou.

## Estrutura principal do repositório

```text
.
├── .github/workflows/       # Automação de coleta
├── dashboard/               # Aplicação Streamlit, consultas e componentes
├── docs/                    # Arquitetura e decisões (ADRs)
├── scripts/                 # Coletores, publicador e validações
├── src/
│   ├── coleta/              # Gravação RAW
│   ├── gold/                # Consolidação e modelo dimensional
│   ├── lakehouse/            # Reprocessamento histórico Silver
│   ├── portfolios/           # Estratégias, simulador e validações
│   └── silver/               # Modelos e transformação Silver
├── specs/                   # Especificações e rastreabilidade
├── tests/                   # Testes unitários e de integração
├── requirements.txt
└── README.md
```

## Segurança e reprodutibilidade

- Nunca versionar `.env`, chaves, tokens ou credenciais.
- Não sobrescrever objetos RAW com conteúdo diferente; o RAW preserva as respostas originais.
- Não preencher datas sem coleta com preços inventados ou preços de outra data.
- Respeitar a PTAX aplicável à data e não utilizar cotações futuras.
- Publicar a Silver somente depois de validar a prévia local.
- Validar o Parquet de carteiras após baixar ou publicar, conferindo esquema, quantidade de registros e integridade SHA-256.
