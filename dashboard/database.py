
import os
from pathlib import Path

import duckdb
from dotenv import load_dotenv


ROOT = Path(__file__).resolve().parents[1]

load_dotenv(ROOT / ".env")

DB_PATH = Path(
    os.getenv(
        "GOLD_DB_PATH",
        str(ROOT / "data" / "gold" / "pokemon.duckdb"),
    )
)


def conectar():
    if not DB_PATH.exists():
        raise FileNotFoundError(
            f"Banco Gold não encontrado: {DB_PATH}. "
            "Execute primeiro python -m src.gold.construir_gold"
        )

    return duckdb.connect(
        str(DB_PATH),
        read_only=True,
    )


def obter_periodo(conn):
    resultado = conn.execute("""
        SELECT
            MIN(data),
            MAX(data)
        FROM fato_preco_diario
    """).fetchone()

    if not resultado[0] or not resultado[1]:
        raise ValueError("A Gold não possui histórico de preços.")

    return resultado[0], resultado[1]
