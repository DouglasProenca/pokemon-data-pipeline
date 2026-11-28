
from datetime import date, datetime
from math import isclose

import duckdb
import pyarrow as pa
import pytest

from src.gold.classificacao import classificar_categoria_selado

from src.gold.consolidar_indicadores import (
    consolidar_ptax,
    consolidar_cdi,
)

from src.gold.construir_gold import (
    validar_entradas,
    registrar_fontes,
    criar_dimensoes,
    criar_fato_cambio,
    criar_fato_preco,
    validar_gold,
)


def criar_ptax(linhas):
    return pa.Table.from_pylist(linhas)


def criar_cdi(linhas):
    return pa.Table.from_pylist(linhas)


def criar_dados_teste():
    colecoes = pa.Table.from_pylist([
        {
            "group_id": 500,
            "nome": "SV99: Coleção Teste",
            "sigla": "TEST",
            "data_lancamento": date(2026, 1, 1),
            "responsavel": "Teste",
        }
    ])

    produtos = pa.Table.from_pylist([
        {
            "product_id": 101,
            "group_id": 500,
            "nome": "Carta de Teste",
            "tipo_produto": "carta",
            "raridade": "Rare",
            "numero": "001",
            "image_url": "https://example.com/card.png",
            "url": "https://example.com/card",
        },
        {
            "product_id": 102,
            "group_id": 500,
            "nome": "SV99 Elite Trainer Box Case",
            "tipo_produto": "selado",
            "raridade": None,
            "numero": None,
            "image_url": "https://example.com/box.png",
            "url": "https://example.com/box",
        }
    ])

    precos = pa.Table.from_pylist([
        {
            "data": date(2026, 11, 5),
            "product_id": 101,
            "group_id": 500,
            "acabamento": "Normal",
            "market_price": 9.0,
            "low_price": 7.5,
            "mid_price": 8.5,
            "high_price": 10.0,
            "moeda": "USD",
            "fonte": "TCGCSV",
            "chave_raw": "raw/preco/05.json",
        },
        {
            "data": date(2026, 11, 6),
            "product_id": 101,
            "group_id": 500,
            "acabamento": "Normal",
            "market_price": 10.0,
            "low_price": 8.0,
            "mid_price": 9.0,
            "high_price": 12.0,
            "moeda": "USD",
            "fonte": "TCGCSV",
            "chave_raw": "raw/preco/06.json",
        },
        {
            "data": date(2026, 11, 8),
            "product_id": 101,
            "group_id": 500,
            "acabamento": "Normal",
            "market_price": 11.0,
            "low_price": 9.0,
            "mid_price": 10.0,
            "high_price": 13.0,
            "moeda": "USD",
            "fonte": "TCGCSV",
            "chave_raw": "raw/preco/08.json",
        },
        {
            "data": date(2026, 11, 9),
            "product_id": 101,
            "group_id": 500,
            "acabamento": "Normal",
            "market_price": None,
            "low_price": 8.0,
            "mid_price": 9.0,
            "high_price": 10.0,
            "moeda": "USD",
            "fonte": "TCGCSV",
            "chave_raw": "raw/preco/09.json",
        },
    ])

    ptax = criar_ptax([
        {
            "data": date(2026, 11, 6),
            "cotacao_compra": 5.50,
            "cotacao_venda": 5.60,
            "data_hora_cotacao": datetime(2026, 11, 6, 13, 0),
            "boletim": "Fechamento",
            "chave_raw": "raw/ptax/06.json",
        },
        {
            "data": date(2026, 11, 9),
            "cotacao_compra": 5.70,
            "cotacao_venda": 5.80,
            "data_hora_cotacao": datetime(2026, 11, 9, 13, 0),
            "boletim": "Fechamento",
            "chave_raw": "raw/ptax/09.json",
        },
    ])

    cdi = criar_cdi([
        {
            "data": date(2026, 11, 6),
            "taxa_dia": 0.050788,
            "chave_raw": "raw/cdi/06.json",
        },
        {
            "data": date(2026, 11, 9),
            "taxa_dia": 0.050788,
            "chave_raw": "raw/cdi/09.json",
        },
    ])

    return {
        "colecao": colecoes,
        "produto": produtos,
        "preco_diario": precos,
        "cambio_diario": ptax,
        "cdi_diario": cdi,
    }


def montar_gold_teste():
    tabelas = criar_dados_teste()

    validar_entradas(tabelas)

    ptax = consolidar_ptax(tabelas["cambio_diario"])
    cdi = consolidar_cdi(tabelas["cdi_diario"])

    conn = duckdb.connect(":memory:")

    registrar_fontes(conn, tabelas, ptax, cdi)

    criar_dimensoes(conn)
    criar_fato_cambio(conn)
    criar_fato_preco(conn)

    return conn, tabelas


def test_consolidar_ptax_remove_repeticoes_identicas():
    tabela = criar_ptax([
        {
            "data": date(2026, 11, 6),
            "cotacao_compra": 5.50,
            "cotacao_venda": 5.60,
            "data_hora_cotacao": datetime(2026, 11, 6, 13, 0),
            "boletim": "Fechamento",
            "chave_raw": "raw/ptax/a.json",
        },
        {
            "data": date(2026, 11, 6),
            "cotacao_compra": 5.50,
            "cotacao_venda": 5.60,
            "data_hora_cotacao": datetime(2026, 11, 6, 14, 0),
            "boletim": "Fechamento",
            "chave_raw": "raw/ptax/b.json",
        },
    ])

    resultado = consolidar_ptax(tabela)
    linha = resultado.to_pylist()[0]

    assert resultado.num_rows == 1
    assert linha["quantidade_origens"] == 2
    assert linha["chaves_raw"] == (
        "raw/ptax/a.json | raw/ptax/b.json"
    )
    assert linha["data_hora_cotacao"] == datetime(
        2026, 11, 6, 14, 0
    )


def test_consolidar_ptax_rejeita_divergencia():
    tabela = criar_ptax([
        {
            "data": date(2026, 11, 6),
            "cotacao_compra": 5.50,
            "cotacao_venda": 5.60,
            "data_hora_cotacao": datetime(2026, 11, 6, 13, 0),
            "boletim": "Fechamento",
            "chave_raw": "raw/ptax/a.json",
        },
        {
            "data": date(2026, 11, 6),
            "cotacao_compra": 5.51,
            "cotacao_venda": 5.60,
            "data_hora_cotacao": datetime(2026, 11, 6, 14, 0),
            "boletim": "Fechamento",
            "chave_raw": "raw/ptax/b.json",
        },
    ])

    with pytest.raises(ValueError, match="PTAX divergente"):
        consolidar_ptax(tabela)


def test_consolidar_ptax_rejeita_boletim_invalido():
    tabela = criar_ptax([
        {
            "data": date(2026, 11, 6),
            "cotacao_compra": 5.50,
            "cotacao_venda": 5.60,
            "data_hora_cotacao": datetime(2026, 11, 6, 13, 0),
            "boletim": "Abertura",
            "chave_raw": "raw/ptax/a.json",
        }
    ])

    with pytest.raises(ValueError, match="Boletim PTAX inválido"):
        consolidar_ptax(tabela)


def test_consolidar_cdi_remove_repeticoes_identicas():
    tabela = criar_cdi([
        {
            "data": date(2026, 11, 6),
            "taxa_dia": 0.050788,
            "chave_raw": "raw/cdi/a.json",
        },
        {
            "data": date(2026, 11, 6),
            "taxa_dia": 0.050788,
            "chave_raw": "raw/cdi/b.json",
        },
    ])

    resultado = consolidar_cdi(tabela)
    linha = resultado.to_pylist()[0]

    assert resultado.num_rows == 1
    assert linha["quantidade_origens"] == 2
    assert linha["chaves_raw"] == (
        "raw/cdi/a.json | raw/cdi/b.json"
    )


def test_consolidar_cdi_rejeita_divergencia():
    tabela = criar_cdi([
        {
            "data": date(2026, 11, 6),
            "taxa_dia": 0.050788,
            "chave_raw": "raw/cdi/a.json",
        },
        {
            "data": date(2026, 11, 6),
            "taxa_dia": 0.060000,
            "chave_raw": "raw/cdi/b.json",
        },
    ])

    with pytest.raises(ValueError, match="CDI divergente"):
        consolidar_cdi(tabela)


def test_gold_aplica_asof_sem_usar_cotacao_futura():
    conn, tabelas = montar_gold_teste()

    try:
        # 05/11: ainda não havia PTAX disponível.
        antes_da_primeira_ptax = conn.execute("""
            SELECT
                ptax_data_aplicada,
                market_price_brl
            FROM fato_preco_diario
            WHERE data = DATE '2026-11-05'
        """).fetchone()

        assert antes_da_primeira_ptax == (None, None)

        # 08/11: domingo deve usar a PTAX de sexta-feira.
        domingo = conn.execute("""
            SELECT
                ptax_data_aplicada,
                cotacao_venda,
                market_price_brl
            FROM fato_preco_diario
            WHERE data = DATE '2026-11-08'
        """).fetchone()

        assert domingo[0] == date(2026, 11, 6)
        assert domingo[1] == pytest.approx(5.60)
        assert domingo[2] == pytest.approx(61.60)

        # 09/11: passa a utilizar o novo fechamento.
        segunda = conn.execute("""
            SELECT
                ptax_data_aplicada,
                cotacao_venda,
                market_price_brl
            FROM fato_preco_diario
            WHERE data = DATE '2026-11-09'
        """).fetchone()

        assert segunda[0] == date(2026, 11, 9)
        assert segunda[1] == pytest.approx(5.80)

        # O market_price nulo da origem continua nulo.
        preco_nulo = conn.execute("""
            SELECT
                market_price_usd,
                market_price_brl,
                low_price_brl
            FROM fato_preco_diario
            WHERE data = DATE '2026-11-09'
        """).fetchone()

        assert preco_nulo[0] is None
        assert preco_nulo[1] is None
        assert preco_nulo[2] == pytest.approx(46.40)

        # No fim de semana, PTAX é carregada e CDI fica zero
        # quando não há observação na data.
        fim_de_semana = conn.execute("""
            SELECT
                ptax_data_aplicada,
                taxa_cdi_dia,
                possui_observacao_cdi
            FROM fato_cambio_diario
            WHERE data = DATE '2026-11-08'
        """).fetchone()

        assert fim_de_semana == (
            date(2026, 11, 6),
            0.0,
            False,
        )

        resultado = validar_gold(
            conn,
            tabelas["preco_diario"].num_rows,
        )

        assert resultado["precos"] == 4
        assert resultado["datas"] == 5
        assert resultado["precos_sem_ptax"] == 1
        assert resultado["dias_sem_ptax"] == 1

    finally:
        conn.close()


def test_validacao_rejeita_ptax_futura():
    conn, tabelas = montar_gold_teste()

    try:
        conn.execute("""
            UPDATE fato_preco_diario
            SET ptax_data_aplicada = DATE '2026-11-06'
            WHERE data = DATE '2026-11-05'
        """)

        with pytest.raises(ValueError, match="PTAX futura"):
            validar_gold(
                conn,
                tabelas["preco_diario"].num_rows,
            )

    finally:
        conn.close()

def test_dimensoes_incluem_serie_categoria_e_semana():
    conn, _ = montar_gold_teste()

    try:
        serie = conn.execute("""
            SELECT serie
            FROM dim_colecao
            WHERE group_id = 500
        """).fetchone()[0]

        categoria = conn.execute("""
            SELECT categoria_selado
            FROM dim_produto
            WHERE product_id = 102
        """).fetchone()[0]

        semana = conn.execute("""
            SELECT semana
            FROM dim_data
            WHERE data = DATE '2026-11-08'
        """).fetchone()[0]

        categoria_carta = conn.execute("""
            SELECT categoria_selado
            FROM dim_produto
            WHERE product_id = 101
        """).fetchone()[0]

        assert serie == "Scarlet & Violet"
        assert categoria == "Elite Trainer Box"
        assert semana == 45
        assert categoria_carta is None

    finally:
        conn.close()

def test_classifica_costco_zapdos_alakazam_como_collection():
    nome = (
        "Costco Scarlet & Violet 151 "
        "Zapdos ex & Alakazam ex Bundle"
    )

    assert classificar_categoria_selado(nome) == "Collection"        