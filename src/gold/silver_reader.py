import io
import os
from pathlib import Path

import boto3
import pyarrow as pa
import pyarrow.parquet as pq
from botocore.config import Config
from botocore.exceptions import ClientError
from dotenv import load_dotenv


ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")


PREFIXOS = {
    "colecao": "silver/colecao/",
    "produto": "silver/produto/",
    "preco_diario": "silver/preco_diario/",
    "cambio_diario": "silver/cambio_diario/",
    "cdi_diario": "silver/cdi_diario/",
}


COLUNAS_OBRIGATORIAS = {
    "colecao": {
        "group_id", "nome", "sigla", "data_lancamento", "responsavel"
    },
    "produto": {
        "product_id", "group_id", "nome", "tipo_produto",
        "raridade", "numero", "image_url", "url"
    },
    "preco_diario": {
        "data", "product_id", "group_id", "acabamento",
        "market_price", "low_price", "mid_price", "high_price",
        "moeda", "fonte", "chave_raw"
    },
    "cambio_diario": {
        "data", "cotacao_compra", "cotacao_venda",
        "data_hora_cotacao", "boletim", "chave_raw"
    },
    "cdi_diario": {
        "data", "taxa_dia", "chave_raw"
    },
}


def criar_cliente_s3():
    obrigatorias = [
        "S3_ENDPOINT",
        "S3_BUCKET",
        "S3_ACCESS_KEY",
        "S3_SECRET_KEY",
    ]

    ausentes = [
        nome for nome in obrigatorias
        if not os.getenv(nome)
    ]

    if ausentes:
        raise RuntimeError(
            f"Variáveis ausentes no .env: {', '.join(ausentes)}"
        )

    return boto3.client(
        "s3",
        endpoint_url=os.getenv("S3_ENDPOINT"),
        aws_access_key_id=os.getenv("S3_ACCESS_KEY"),
        aws_secret_access_key=os.getenv("S3_SECRET_KEY"),
        region_name=os.getenv("S3_REGION", "us-east-1"),
        config=Config(
            signature_version="s3v4",
            s3={"addressing_style": "path"},
            retries={
                "max_attempts": 5,
                "mode": "standard",
            },
        ),
    )


def listar_parquets(s3, bucket, prefixo):
    paginator = s3.get_paginator("list_objects_v2")
    arquivos = []

    for pagina in paginator.paginate(
        Bucket=bucket,
        Prefix=prefixo,
    ):
        for objeto in pagina.get("Contents", []):
            chave = objeto["Key"]

            if chave.endswith(".parquet"):
                arquivos.append(chave)

    return sorted(arquivos)


def ler_parquet_remoto(s3, bucket, chave):
    resposta = s3.get_object(
        Bucket=bucket,
        Key=chave,
    )

    conteudo = resposta["Body"].read()

    return pq.read_table(io.BytesIO(conteudo))


def ler_prefixo(s3, bucket, prefixo):
    arquivos = listar_parquets(s3, bucket, prefixo)

    if not arquivos:
        raise RuntimeError(
            f"Nenhum arquivo Parquet encontrado em {prefixo}"
        )

    tabelas = [
        ler_parquet_remoto(s3, bucket, chave)
        for chave in arquivos
    ]

    try:
        tabela = pa.concat_tables(
            tabelas,
            promote_options="permissive",
        )
    except TypeError:
        tabela = pa.concat_tables(
            tabelas,
            promote=True,
        )

    return tabela, arquivos


def validar_tabelas(tabelas):
    for nome, tabela in tabelas.items():
        esperadas = COLUNAS_OBRIGATORIAS[nome]
        encontradas = set(tabela.schema.names)

        ausentes = esperadas - encontradas

        if ausentes:
            raise RuntimeError(
                f"Silver {nome}: colunas ausentes: "
                f"{sorted(ausentes)}"
            )

        if tabela.num_rows == 0:
            raise RuntimeError(
                f"Silver {nome}: nenhum registro encontrado."
            )

    grupos_colecoes = set(
        tabelas["colecao"]["group_id"].to_pylist()
    )
    grupos_produtos = set(
        tabelas["produto"]["group_id"].to_pylist()
    )
    grupos_precos = set(
        tabelas["preco_diario"]["group_id"].to_pylist()
    )

    if not grupos_produtos.issubset(grupos_colecoes):
        raise RuntimeError(
            "Existem produtos sem coleção correspondente."
        )

    if not grupos_precos.issubset(grupos_produtos):
        raise RuntimeError(
            "Existem preços sem catálogo correspondente."
        )


def carregar_silver():
    s3 = criar_cliente_s3()
    bucket = os.getenv("S3_BUCKET")

    tabelas = {}
    arquivos_por_tabela = {}

    for nome, prefixo in PREFIXOS.items():
        tabela, arquivos = ler_prefixo(
            s3,
            bucket,
            prefixo,
        )

        tabelas[nome] = tabela
        arquivos_por_tabela[nome] = arquivos

    validar_tabelas(tabelas)

    return tabelas, arquivos_por_tabela


if __name__ == "__main__":
    try:
        tabelas, arquivos = carregar_silver()

        print("=" * 60)
        print("LEITURA DA SILVER CONCLUÍDA")
        print("=" * 60)

        for nome, tabela in tabelas.items():
            print(
                f"{nome}: {tabela.num_rows:,} registros "
                f"| {len(arquivos[nome])} arquivo(s)"
            )

        grupos = sorted(
            tabelas["colecao"]["group_id"].to_pylist()
        )

        print(f"\nGrupos encontrados: {grupos}")
        print("\nValidação estrutural concluída.")

    except (RuntimeError, ClientError, OSError) as erro:
        raise SystemExit(f"Erro ao carregar Silver: {erro}")