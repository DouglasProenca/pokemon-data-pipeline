
import os

from dashboard.database import conectar, obter_periodo
from dashboard.queries import (
    consultar_ranking_valorizacao,
    consultar_evolucao_selados_vs_cartas,
    consultar_indice_colecoes,
    consultar_concentracao_raridade,
    consultar_risco_retorno,
)


def main():
    conn = conectar()

    try:
        inicio, fim = obter_periodo(conn)
        group_id = int(os.getenv("TCG_GROUP_ID", "24380"))

        # Normal evita somar múltiplas variantes da mesma carta.
        acabamento = "Preferencial"

        print("=" * 65)
        print("DIAGNÓSTICO DAS CONSULTAS DO DASHBOARD")
        print("=" * 65)

        maiores, menores = consultar_ranking_valorizacao(
            conn,
            group_id,
            inicio,
            fim,
        )

        print("\n1. RANKING DE VALORIZAÇÃO")
        print(f"Maiores altas: {len(maiores)}")
        print(f"Maiores baixas: {len(menores)}")

        for item in maiores[:3]:
            print(
                item["nome"],
                item["acabamento"],
                round(item["retorno_total_pct"], 2),
            )

        evolucao = consultar_evolucao_selados_vs_cartas(
            conn,
            group_id,
            inicio,
            fim,
            acabamento,
        )

        print("\n2. SELADOS VS. CARTAS")
        print(f"Dias com dados: {len(evolucao)}")

        colecoes = consultar_indice_colecoes(
            conn,
            inicio,
            fim,
            acabamento,
        )

        print("\n3. ÍNDICE DAS COLEÇÕES")
        print(f"Registros: {len(colecoes)}")
        print(
            "Coleções:",
            sorted({r["sigla"] for r in colecoes}),
        )

        concentracao = consultar_concentracao_raridade(
            conn,
            group_id,
            fim,
            acabamento,
        )

        print("\n4. CONCENTRAÇÃO POR RARIDADE")
        print(
            "Categorias:",
            len(concentracao["por_raridade"]),
        )
        print(
            "Itens para atingir 80%:",
            concentracao["quantidade_itens_80"],
        )

        risco = consultar_risco_retorno(
            conn,
            inicio,
            fim,
            acabamento="Todos",
        )

        print("\n5. RISCO E RETORNO")
        print(f"Cartas elegíveis: {len(risco)}")

        for item in risco[:3]:
            print(
                item["nome"],
                item["acabamento"],
                round(item["retorno_acumulado_pct"], 2),
                round(item["volatilidade_diaria_pct"], 2),
            )

        print("\nDiagnóstico concluído.")

    finally:
        conn.close()


if __name__ == "__main__":
    main()
