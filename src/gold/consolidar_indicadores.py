from collections import defaultdict
from datetime import date
from math import isclose

import pyarrow as pa

from src.gold.silver_reader import carregar_silver


def valores_iguais(a, b):
    if a is None or b is None:
        return a is b

    return isclose(
        float(a),
        float(b),
        rel_tol=0,
        abs_tol=1e-12,
    )

def normalizar_boletim(valor):
    texto = " ".join(str(valor or "").split())

    if texto.casefold() in {
        "fechamento",
        "fechamento ptax",
    }:
        return "Fechamento"

    return texto

def consolidar_ptax(tabela):
    registros = defaultdict(list)

    for linha in tabela.to_pylist():
        registros[linha["data"]].append(linha)

    consolidados = []

    for data, ocorrencias in sorted(registros.items()):
        referencia = ocorrencias[0]
        
        boletim_referencia = normalizar_boletim(
            referencia["boletim"]
        )

        for atual in ocorrencias[1:]:
            boletim_atual = normalizar_boletim(
                atual["boletim"]
            )

            iguais = (
                valores_iguais(
                    referencia["cotacao_compra"],
                    atual["cotacao_compra"],
                )
                and valores_iguais(
                    referencia["cotacao_venda"],
                    atual["cotacao_venda"],
                )
                and boletim_referencia == boletim_atual
            )

            if not iguais:
                raise ValueError(
                    f"PTAX divergente em {data}. "
                    f"Chaves: {referencia.get('chave_raw')} "
                    f"e {atual.get('chave_raw')}"
                )

        if boletim_referencia != "Fechamento":
            raise ValueError(
                f"Boletim PTAX inválido em {data}: "
                f"{referencia['boletim']}"
            )

        timestamps = [
            item["data_hora_cotacao"]
            for item in ocorrencias
            if item.get("data_hora_cotacao") is not None
        ]

        chaves = sorted({
            item["chave_raw"]
            for item in ocorrencias
            if item.get("chave_raw")
        })

        consolidados.append({
            "data": data,
            "cotacao_compra": referencia["cotacao_compra"],
            "cotacao_venda": referencia["cotacao_venda"],
            "data_hora_cotacao": max(timestamps) if timestamps else None,
            "boletim": boletim_referencia,
            "chaves_raw": " | ".join(chaves),
            "quantidade_origens": len(ocorrencias),
        })

    if not consolidados:
        raise ValueError("Nenhum registro PTAX encontrado.")

    return pa.Table.from_pylist(consolidados)


def consolidar_cdi(tabela):
    registros = defaultdict(list)

    for linha in tabela.to_pylist():
        registros[linha["data"]].append(linha)

    consolidados = []

    for data, ocorrencias in sorted(registros.items()):
        referencia = ocorrencias[0]

        for atual in ocorrencias[1:]:
            if not valores_iguais(
                referencia["taxa_dia"],
                atual["taxa_dia"],
            ):
                raise ValueError(
                    f"CDI divergente em {data}. "
                    f"Chaves: {referencia.get('chave_raw')} "
                    f"e {atual.get('chave_raw')}"
                )

        chaves = sorted({
            item["chave_raw"]
            for item in ocorrencias
            if item.get("chave_raw")
        })

        consolidados.append({
            "data": data,
            "taxa_dia": referencia["taxa_dia"],
            "chaves_raw": " | ".join(chaves),
            "quantidade_origens": len(ocorrencias),
        })

    if not consolidados:
        raise ValueError("Nenhum registro CDI encontrado.")

    return pa.Table.from_pylist(consolidados)


def main():
    tabelas, arquivos = carregar_silver()

    ptax_original = tabelas["cambio_diario"]
    cdi_original = tabelas["cdi_diario"]

    ptax = consolidar_ptax(ptax_original)
    cdi = consolidar_cdi(cdi_original)

    print("=" * 60)
    print("CONSOLIDAÇÃO DE INDICADORES")
    print("=" * 60)

    print("\nPTAX")
    print(f"Registros originais: {ptax_original.num_rows}")
    print(f"Datas consolidadas: {ptax.num_rows}")
    print(
        f"Repetições eliminadas: "
        f"{ptax_original.num_rows - ptax.num_rows}"
    )

    print("\nCDI")
    print(f"Registros originais: {cdi_original.num_rows}")
    print(f"Datas consolidadas: {cdi.num_rows}")
    print(
        f"Repetições eliminadas: "
        f"{cdi_original.num_rows - cdi.num_rows}"
    )

    print("\n=== AMOSTRA PTAX ===")
    for linha in ptax.slice(0, 3).to_pylist():
        print(
            linha["data"],
            linha["cotacao_compra"],
            linha["cotacao_venda"],
            f"Origens: {linha['quantidade_origens']}",
        )

    print("\n=== AMOSTRA CDI ===")
    for linha in cdi.slice(0, 3).to_pylist():
        print(
            linha["data"],
            linha["taxa_dia"],
            f"Origens: {linha['quantidade_origens']}",
        )

    print("\nConsolidação concluída sem divergências.")


if __name__ == "__main__":
    main()