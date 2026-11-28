from __future__ import annotations

import argparse
from pathlib import Path


def _table_exists(conn, table_name: str) -> bool:
    return conn.execute(
        """SELECT COUNT(*) FROM information_schema.tables
           WHERE table_schema = 'main' AND table_name = ?""",
        [table_name],
    ).fetchone()[0] > 0


def _describe(conn, table_name: str) -> list[tuple]:
    return conn.execute(f'DESCRIBE "{table_name}"').fetchall()


def diagnose(db_path: Path, group_id: int) -> None:
    try:
        import duckdb
    except ImportError as exc:
        raise SystemExit(
            "DuckDB não está instalado no ambiente. Instale as dependências do projeto."
        ) from exc

    if not db_path.is_file():
        raise SystemExit(f"Banco DuckDB não encontrado: {db_path}")

    conn = duckdb.connect(str(db_path), read_only=True)
    try:
        required = ("dim_produto", "fato_preco_diario", "fato_cambio_diario")
        missing = [name for name in required if not _table_exists(conn, name)]
        if missing:
            raise SystemExit(
                "Tabelas obrigatórias ausentes na Gold: " + ", ".join(missing)
            )

        print(f"BANCO: {db_path}")
        print(f"GROUP_ID: {group_id}")
        print("MODO: somente leitura")

        for table_name in required:
            print(f"\n--- ESQUEMA: {table_name} ---")
            for column in _describe(conn, table_name):
                print(f"{column[0]}: {column[1]}")

        product_count = conn.execute(
            "SELECT COUNT(*) FROM dim_produto WHERE group_id = ?", [group_id]
        ).fetchone()[0]
        print(f"\nPRODUTOS_DIM: {product_count}")

        price_summary = conn.execute(
            """
            SELECT
                MIN(data), MAX(data), COUNT(*),
                COUNT(*) FILTER (WHERE market_price_usd IS NOT NULL AND market_price_usd > 0),
                COUNT(*) FILTER (WHERE market_price_usd IS NULL)
            FROM fato_preco_diario
            WHERE group_id = ?
            """,
            [group_id],
        ).fetchone()
        print("PREÇOS (data_inicial, data_final, linhas, preços_válidos, preços_nulos):")
        print(price_summary)

        first_date = price_summary[0]
        if first_date is None:
            raise SystemExit(f"Nenhum preço encontrado para group_id={group_id}")

        target_rows = conn.execute(
            """
            SELECT f.product_id, d.nome, d.tipo_produto, f.acabamento,
                   f.market_price_usd
            FROM fato_preco_diario f
            INNER JOIN dim_produto d
              ON d.group_id = f.group_id
             AND d.product_id = f.product_id
            WHERE f.group_id = ?
              AND f.data = ?
              AND f.product_id = 644298
            ORDER BY f.market_price_usd DESC NULLS LAST
            """,
            [group_id, first_date],
        ).fetchall()
        print(f"\nATIVO-ALVO SELADO NA DATA INICIAL ({first_date}):")
        print(target_rows if target_rows else "SEM PREÇO/REGISTRO NESSA DATA")

        fx_summary = conn.execute(
            """
            SELECT MIN(data), MAX(data), COUNT(*),
                   COUNT(*) FILTER (WHERE ptax_data_aplicada > data),
                   COUNT(*) FILTER (WHERE cotacao_compra IS NULL OR cotacao_venda IS NULL)
            FROM fato_cambio_diario
            WHERE data BETWEEN ? AND ?
            """,
            [first_date, price_summary[1]],
        ).fetchone()
        print("\nCÂMBIO (data_inicial, data_final, linhas, PTAX_futura, PTAX_nula):")
        print(fx_summary)

        if fx_summary[2] == 0:
            print("AVISO: não há linhas de fato_cambio_diario para o período.")
        elif fx_summary[3] or fx_summary[4]:
            print("AVISO: revisar PTAX antes da simulação.")
        else:
            print("CHECAGEM DE PTAX: sem PTAX futura ou nula no período consultado.")

    finally:
        conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Diagnóstico somente-leitura das tabelas Gold necessárias às carteiras."
    )
    parser.add_argument("--db", type=Path, default=Path("data/gold/pokemon.duckdb"))
    parser.add_argument("--group-id", type=int, default=24380)
    args = parser.parse_args()
    diagnose(args.db, args.group_id)


if __name__ == "__main__":
    main()
