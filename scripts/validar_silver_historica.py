
from pathlib import Path

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq


ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "data" / "silver_preview"

GROUP_ID = 24380

ARQUIVOS = {
    "colecao": [
        BASE / "colecao" / f"group_id={GROUP_ID}" / "colecao.parquet"
    ],
    "produto": [
        BASE / "produto" / f"group_id={GROUP_ID}" / "produto.parquet"
    ],
    "preco_diario": sorted(
        (
            BASE / "preco_diario"
            / f"group_id={GROUP_ID}"
        ).glob("data=*/preco.parquet")
    ),
    "cambio_diario": [
        BASE / "cambio_diario"
        / f"group_id={GROUP_ID}"
        / "cambio.parquet"
    ],
    "cdi_diario": [
        BASE / "cdi_diario"
        / f"group_id={GROUP_ID}"
        / "cdi.parquet"
    ],
}



def carregar_tabela(nome, caminhos):

    if not caminhos:
        raise FileNotFoundError(
            f"Nenhum arquivo encontrado para {nome}"
        )

    tabelas = []

    for caminho in caminhos:

        if not caminho.exists():
            raise FileNotFoundError(caminho)

        # Leitura fisica do Parquet, sem inferir
        # colunas a partir dos diretorios de particao.
        tabela = pq.ParquetFile(caminho).read()

        tabelas.append(tabela)

    tabela = pa.concat_tables(tabelas)

    print(f"\n=== {nome.upper()} ===")
    print(f"Arquivos: {len(caminhos)}")
    print(f"Registros: {tabela.num_rows}")

    for campo in tabela.schema:
        print(f"{campo.name}: {campo.type}")

    return tabela



def main():

    print("=" * 60)
    print("VALIDACAO HISTORICA DA CAMADA SILVER")
    print("=" * 60)

    con = duckdb.connect()

    tabelas = {}

    for nome, caminhos in ARQUIVOS.items():

        tabela = carregar_tabela(nome, caminhos)

        con.register(nome, tabela)

        tabelas[nome] = tabela

    # Classificacao dos produtos
    print("\n=== CLASSIFICACAO ===")

    classificacao = con.execute("""
        SELECT tipo_produto, COUNT(*)
        FROM produto
        GROUP BY tipo_produto
        ORDER BY tipo_produto
    """).fetchall()

    for tipo, quantidade in classificacao:
        print(f"{tipo}: {quantidade}")

    # Produtos sem preco
    sem_preco = con.execute("""
        SELECT COUNT(*)
        FROM produto p
        WHERE NOT EXISTS (
            SELECT 1
            FROM preco_diario pr
            WHERE pr.product_id = p.product_id
        )
    """).fetchone()[0]

    # Precos sem produto
    precos_orfaos = con.execute("""
        SELECT COUNT(*)
        FROM preco_diario pr
        WHERE NOT EXISTS (
            SELECT 1
            FROM produto p
            WHERE p.product_id = pr.product_id
        )
    """).fetchone()[0]

    # Produtos duplicados
    produtos_duplicados = con.execute("""
        SELECT COUNT(*) - COUNT(DISTINCT product_id)
        FROM produto
    """).fetchone()[0]

    # Chave logica dos precos
    precos_duplicados = con.execute("""
        SELECT COUNT(*)
        FROM (
            SELECT data, product_id, acabamento
            FROM preco_diario
            GROUP BY data, product_id, acabamento
            HAVING COUNT(*) > 1
        ) d
    """).fetchone()[0]

    # CDI por data
    cdi_duplicado = con.execute("""
        SELECT COUNT(*)
        FROM (
            SELECT data
            FROM cdi_diario
            GROUP BY data
            HAVING COUNT(*) > 1
        ) d
    """).fetchone()[0]

    # PTAX por data
    ptax_duplicada = con.execute("""
        SELECT COUNT(*)
        FROM (
            SELECT data
            FROM cambio_diario
            GROUP BY data
            HAVING COUNT(*) > 1
        ) d
    """).fetchone()[0]

    # PTAX somente fechamento
    ptax_invalida = con.execute("""
        SELECT COUNT(*)
        FROM cambio_diario
        WHERE boletim <> 'Fechamento'
    """).fetchone()[0]

    print("\n=== INTEGRIDADE HISTORICA ===")
    print(f"Produtos sem preco: {sem_preco}")
    print(f"Precos sem produto: {precos_orfaos}")
    print(f"Produtos duplicados: {produtos_duplicados}")
    print(f"Chaves de preco duplicadas: {precos_duplicados}")
    print(f"Datas CDI duplicadas: {cdi_duplicado}")
    print(f"Datas PTAX duplicadas: {ptax_duplicada}")
    print(f"Boletins PTAX invalidos: {ptax_invalida}")

    resultados = {
        "Precos sem produto": precos_orfaos,
        "Produtos duplicados": produtos_duplicados,
        "Precos duplicados": precos_duplicados,
        "Datas CDI duplicadas": cdi_duplicado,
        "Datas PTAX duplicadas": ptax_duplicada,
        "Boletins PTAX invalidos": ptax_invalida,
    }

    print("\n=== RESULTADO ===")

    for nome, quantidade in resultados.items():
        status = "OK" if quantidade == 0 else "FALHA"
        print(f"{nome}: {status}")

    con.close()

    if any(resultados.values()):
        raise RuntimeError(
            "Foram encontradas inconsistencias na Silver."
        )

    print("\nValidacao historica concluida com sucesso!")


if __name__ == "__main__":
    main()
