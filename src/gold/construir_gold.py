
import os
import shutil
from pathlib import Path

import duckdb

import pyarrow as pa

from src.gold.classificacao import (
    classificar_serie,
    classificar_categoria_selado,
)

from src.gold.silver_reader import carregar_silver
from src.gold.consolidar_indicadores import (
    consolidar_ptax,
    consolidar_cdi,
)


ROOT = Path(__file__).resolve().parents[2]
GOLD_DIR = ROOT / "data" / "gold"

DB_FINAL = GOLD_DIR / "pokemon.duckdb"
DB_TEMP = GOLD_DIR / "pokemon.tmp.duckdb"

PARQUET_FINAL = GOLD_DIR / "parquet"
PARQUET_TEMP = GOLD_DIR / "parquet.tmp"
PARQUET_BACKUP = GOLD_DIR / "parquet.backup"

TABELAS_GOLD = [
    "dim_colecao",
    "dim_produto",
    "dim_data",
    "dim_acabamento",
    "fato_preco_diario",
    "fato_cambio_diario",
]


def contar(conn, tabela):
    return conn.execute(
        f"SELECT COUNT(*) FROM {tabela}"
    ).fetchone()[0]


def validar_entradas(tabelas):
    colecoes = tabelas["colecao"].to_pylist()
    produtos = tabelas["produto"].to_pylist()
    precos = tabelas["preco_diario"].to_pylist()

    chaves_produtos = [
        (p["group_id"], p["product_id"])
        for p in produtos
    ]

    if len(chaves_produtos) != len(set(chaves_produtos)):
        raise ValueError("Produtos duplicados na Silver.")

    conjunto_produtos = set(chaves_produtos)

    chaves_precos = [
        (
            p["data"],
            p["group_id"],
            p["product_id"],
            p["acabamento"],
        )
        for p in precos
    ]

    if len(chaves_precos) != len(set(chaves_precos)):
        raise ValueError("Preços duplicados na Silver.")

    grupos_colecoes = {c["group_id"] for c in colecoes}
    grupos_produtos = {p["group_id"] for p in produtos}
    grupos_precos = {p["group_id"] for p in precos}

    if not grupos_produtos.issubset(grupos_colecoes):
        raise ValueError("Produto sem coleção correspondente.")

    if not grupos_precos.issubset(grupos_produtos):
        raise ValueError("Preço de grupo sem catálogo.")

    for preco in precos:
        chave = (preco["group_id"], preco["product_id"])

        if chave not in conjunto_produtos:
            raise ValueError(
                f"Preço sem produto: {chave}"
            )

        if preco["moeda"] != "USD":
            raise ValueError(
                f"Moeda não suportada: {preco['moeda']}"
            )

        if not preco["acabamento"]:
            raise ValueError(
                "Preço encontrado sem acabamento."
            )

    if not precos:
        raise ValueError("Não existem preços na Silver.")


def registrar_fontes(conn, tabelas, ptax, cdi):
    # Enriquece as coleções com a série correspondente.
    colecoes = tabelas["colecao"]
    nomes_colecoes = colecoes["nome"].to_pylist()

    series = [
        classificar_serie(nome)
        for nome in nomes_colecoes
    ]

    nao_classificadas = [
        nome
        for nome, serie in zip(nomes_colecoes, series)
        if serie == "Não classificada"
    ]

    if nao_classificadas:
        raise ValueError(
            f"Coleções sem série classificada: {nao_classificadas}"
        )

    colecoes = colecoes.append_column(
        "serie",
        pa.array(series, type=pa.string()),
    )

    # Enriquece os produtos selados com sua categoria.
    produtos = tabelas["produto"]
    nomes_produtos = produtos["nome"].to_pylist()
    tipos_produtos = produtos["tipo_produto"].to_pylist()

    categorias = []

    for nome, tipo in zip(nomes_produtos, tipos_produtos):
        if tipo.lower() == "selado":
            categoria = classificar_categoria_selado(nome)

            if categoria == "Other":
                raise ValueError(
                    f"Produto selado sem categoria: {nome}"
                )

            categorias.append(categoria)

        elif tipo.lower() == "carta":
            categorias.append(None)

        else:
            raise ValueError(
                f"Tipo de produto não reconhecido: {tipo}"
            )

    produtos = produtos.append_column(
        "categoria_selado",
        pa.array(categorias, type=pa.string()),
    )

    conn.register("stg_colecao", colecoes)
    conn.register("stg_produto", produtos)
    conn.register("stg_preco_diario", tabelas["preco_diario"])
    conn.register("stg_ptax", ptax)
    conn.register("stg_cdi", cdi)


def criar_dimensoes(conn):
    conn.execute("""
        CREATE OR REPLACE TABLE dim_colecao AS
        SELECT
            group_id,
            nome,
            sigla,
            serie,
            data_lancamento,
            responsavel
        FROM stg_colecao
        ORDER BY group_id
    """)

    conn.execute("""
        CREATE OR REPLACE TABLE dim_produto AS
        SELECT
        ROW_NUMBER() OVER (
            ORDER BY group_id, product_id
        ) AS produto_sk,
        group_id,
        product_id,
        nome,
        tipo_produto,
        categoria_selado,
        raridade,
        numero,
        image_url,
        url
    FROM stg_produto
    ORDER BY group_id, product_id
    """)

    conn.execute("""
    CREATE OR REPLACE TABLE dim_data AS
    SELECT
        CAST(d AS DATE) AS data,
        EXTRACT(YEAR FROM d)::INTEGER AS ano,
        EXTRACT(MONTH FROM d)::INTEGER AS mes,
        EXTRACT(DAY FROM d)::INTEGER AS dia,
        EXTRACT(QUARTER FROM d)::INTEGER AS trimestre,
        EXTRACT(WEEK FROM d)::INTEGER AS semana,
        STRFTIME(d, '%G-W%V') AS ano_semana,
        EXTRACT(ISODOW FROM d)::INTEGER AS dia_semana,
        STRFTIME(d, '%A') AS nome_dia_semana,
        STRFTIME(d, '%Y-%m') AS ano_mes,
        EXTRACT(ISODOW FROM d) IN (6, 7) AS eh_fim_semana
    FROM GENERATE_SERIES(
        (
            SELECT MIN(data)::TIMESTAMP
            FROM stg_preco_diario
        ),
        (
            SELECT MAX(data)::TIMESTAMP
            FROM stg_preco_diario
        ),
        INTERVAL '1 day'
    ) AS calendario(d)
    ORDER BY data
    """)

    conn.execute("""
        CREATE OR REPLACE TABLE dim_acabamento AS
        SELECT
            ROW_NUMBER() OVER (
                ORDER BY acabamento
            ) AS acabamento_sk,
            acabamento
        FROM (
            SELECT DISTINCT acabamento
            FROM stg_preco_diario
        )
        ORDER BY acabamento
    """)


def criar_fato_cambio(conn):
    conn.execute("""
        CREATE OR REPLACE TABLE fato_cambio_diario AS

        WITH ptax_por_dia AS (
            SELECT
                d.data,
                p.data AS ptax_data_aplicada,
                p.cotacao_compra,
                p.cotacao_venda,
                p.data_hora_cotacao,
                p.boletim,
                p.chaves_raw AS ptax_chaves_raw,
                p.quantidade_origens AS ptax_quantidade_origens

            FROM dim_data d

            ASOF LEFT JOIN stg_ptax p
                ON d.data >= p.data
        )

        SELECT
            p.data,
            p.ptax_data_aplicada,
            p.cotacao_compra,
            p.cotacao_venda,
            p.data_hora_cotacao,
            p.boletim,

            COALESCE(c.taxa_dia, 0.0) AS taxa_cdi_dia,

            c.data IS NOT NULL AS possui_observacao_cdi,

            p.ptax_chaves_raw,
            c.chaves_raw AS cdi_chaves_raw,

            COALESCE(
                p.ptax_quantidade_origens, 0
            ) AS ptax_quantidade_origens,

            COALESCE(
                c.quantidade_origens, 0
            ) AS cdi_quantidade_origens

        FROM ptax_por_dia p

        LEFT JOIN stg_cdi c
            ON p.data = c.data

        ORDER BY p.data
    """)


def criar_fato_preco(conn):
    conn.execute("""
        CREATE OR REPLACE TABLE fato_preco_diario AS

        WITH precos_com_ptax AS (
            SELECT
                p.*,

                fx.data AS ptax_data_aplicada,
                fx.cotacao_compra,
                fx.cotacao_venda,
                fx.chaves_raw AS ptax_chaves_raw,
                fx.quantidade_origens AS ptax_quantidade_origens

            FROM stg_preco_diario p

            ASOF LEFT JOIN stg_ptax fx
                ON p.data >= fx.data
        )

        SELECT
            p.data,

            dp.produto_sk,
            p.group_id,
            p.product_id,

            da.acabamento_sk,
            p.acabamento,

            p.market_price AS market_price_usd,
            p.low_price AS low_price_usd,
            p.mid_price AS mid_price_usd,
            p.high_price AS high_price_usd,

            p.cotacao_compra,
            p.cotacao_venda,
            p.ptax_data_aplicada,

            p.market_price * p.cotacao_venda
                AS market_price_brl,

            p.low_price * p.cotacao_venda
                AS low_price_brl,

            p.mid_price * p.cotacao_venda
                AS mid_price_brl,

            p.high_price * p.cotacao_venda
                AS high_price_brl,

            p.moeda,
            p.fonte,
            p.chave_raw,

            p.ptax_chaves_raw,
            COALESCE(
                p.ptax_quantidade_origens, 0
            ) AS ptax_quantidade_origens

        FROM precos_com_ptax p

        INNER JOIN dim_produto dp
            ON dp.group_id = p.group_id
           AND dp.product_id = p.product_id

        INNER JOIN dim_acabamento da
            ON da.acabamento = p.acabamento

        ORDER BY
            p.data,
            p.group_id,
            p.product_id,
            p.acabamento
    """)


def validar_gold(conn, quantidade_precos):
    quantidade_produtos = contar(conn, "dim_produto")
    quantidade_fatos = contar(conn, "fato_preco_diario")
    quantidade_datas = contar(conn, "dim_data")
    quantidade_cambio = contar(conn, "fato_cambio_diario")

    if quantidade_fatos != quantidade_precos:
        raise ValueError(
            "Quantidade de preços Gold diferente da Silver: "
            f"{quantidade_fatos} != {quantidade_precos}"
        )

    if quantidade_cambio != quantidade_datas:
        raise ValueError(
            "A fato_cambio_diario não possui uma linha "
            "para cada data da dimensão."
        )

    duplicados = conn.execute("""
        SELECT COUNT(*)
        FROM (
            SELECT group_id, product_id
            FROM dim_produto
            GROUP BY group_id, product_id
            HAVING COUNT(*) > 1
        )
    """).fetchone()[0]

    if duplicados:
        raise ValueError("Existem produtos duplicados na Gold.")

    duplicados = conn.execute("""
        SELECT COUNT(*)
        FROM (
            SELECT data, group_id, product_id, acabamento
            FROM fato_preco_diario
            GROUP BY data, group_id, product_id, acabamento
            HAVING COUNT(*) > 1
        )
    """).fetchone()[0]

    if duplicados:
        raise ValueError("Existem preços duplicados na Gold.")

    precos_futuros = conn.execute("""
        SELECT COUNT(*)
        FROM fato_preco_diario
        WHERE ptax_data_aplicada > data
    """).fetchone()[0]

    if precos_futuros:
        raise ValueError(
            "Foram encontradas conversões usando PTAX futura."
        )

    erros_conversao = conn.execute("""
        SELECT COUNT(*)
        FROM fato_preco_diario
        WHERE market_price_usd IS NOT NULL
          AND cotacao_venda IS NOT NULL
          AND ABS(
              market_price_brl -
              (market_price_usd * cotacao_venda)
          ) > 0.000001
    """).fetchone()[0]

    if erros_conversao:
        raise ValueError(
            "Foram encontradas conversões BRL inconsistentes."
        )

    precos_sem_ptax = conn.execute("""
        SELECT COUNT(*)
        FROM fato_preco_diario
        WHERE ptax_data_aplicada IS NULL
    """).fetchone()[0]

    dias_sem_ptax = conn.execute("""
        SELECT COUNT(*)
        FROM fato_cambio_diario
        WHERE ptax_data_aplicada IS NULL
    """).fetchone()[0]

    return {
        "produtos": quantidade_produtos,
        "precos": quantidade_fatos,
        "datas": quantidade_datas,
        "cambio": quantidade_cambio,
        "precos_sem_ptax": precos_sem_ptax,
        "dias_sem_ptax": dias_sem_ptax,
    }


def exportar_parquets(conn, destino):
    destino.mkdir(parents=True, exist_ok=True)

    for tabela in TABELAS_GOLD:
        arquivo = destino / f"{tabela}.parquet"
        caminho_sql = str(arquivo).replace("'", "''")

        conn.execute(
            f"""
            COPY {tabela}
            TO '{caminho_sql}'
            (FORMAT PARQUET, COMPRESSION ZSTD)
            """
        )


def promover_parquets():
    if PARQUET_BACKUP.exists():
        shutil.rmtree(PARQUET_BACKUP)

    tinha_anterior = PARQUET_FINAL.exists()

    if tinha_anterior:
        os.replace(PARQUET_FINAL, PARQUET_BACKUP)

    try:
        os.replace(PARQUET_TEMP, PARQUET_FINAL)
    except Exception:
        if tinha_anterior and PARQUET_BACKUP.exists():
            os.replace(PARQUET_BACKUP, PARQUET_FINAL)
        raise

    if PARQUET_BACKUP.exists():
        shutil.rmtree(PARQUET_BACKUP)


def construir_gold():
    GOLD_DIR.mkdir(parents=True, exist_ok=True)

    if DB_TEMP.exists():
        DB_TEMP.unlink()

    if PARQUET_TEMP.exists():
        shutil.rmtree(PARQUET_TEMP)

    conn = None

    try:
        print("Carregando Silver do RustFS...")
        tabelas, arquivos = carregar_silver()

        validar_entradas(tabelas)

        print("Consolidando PTAX e CDI...")
        ptax = consolidar_ptax(tabelas["cambio_diario"])
        cdi = consolidar_cdi(tabelas["cdi_diario"])

        conn = duckdb.connect(str(DB_TEMP))

        registrar_fontes(conn, tabelas, ptax, cdi)

        print("Criando dimensões...")
        criar_dimensoes(conn)

        print("Criando fato de câmbio...")
        criar_fato_cambio(conn)

        print("Criando fato de preços com ASOF JOIN...")
        criar_fato_preco(conn)

        print("Validando modelo dimensional...")
        resultado = validar_gold(
            conn,
            tabelas["preco_diario"].num_rows,
        )

        print("Exportando tabelas em Parquet...")
        exportar_parquets(conn, PARQUET_TEMP)

        conn.close()
        conn = None

        # Publica o banco somente depois da construção e validação.
        os.replace(DB_TEMP, DB_FINAL)

        # Promove os Parquets validados.
        promover_parquets()

        print("\n" + "=" * 60)
        print("CAMADA GOLD CONSTRUÍDA COM SUCESSO")
        print("=" * 60)

        for tabela in TABELAS_GOLD:
            print(f"{tabela}: {contar_tabela_final(tabela):,} registros")

        print("\nValidações:")
        print(f"Preços sem PTAX aplicável: {resultado['precos_sem_ptax']}")
        print(f"Dias sem PTAX aplicável: {resultado['dias_sem_ptax']}")
        print("Preços com PTAX futura: 0")
        print("Duplicidades: 0")

        print(f"\nBanco: {DB_FINAL}")
        print(f"Parquets: {PARQUET_FINAL}")

    except Exception:
        if conn is not None:
            conn.close()

        if DB_TEMP.exists():
            DB_TEMP.unlink()

        if PARQUET_TEMP.exists():
            shutil.rmtree(PARQUET_TEMP)

        raise


def contar_tabela_final(tabela):
    conn = duckdb.connect(str(DB_FINAL), read_only=True)

    try:
        return contar(conn, tabela)
    finally:
        conn.close()


if __name__ == "__main__":
    construir_gold()
