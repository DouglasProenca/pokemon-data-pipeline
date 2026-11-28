
import streamlit as st


def moeda_brl(valor):
    if valor is None:
        return "—"
    return f"R$ {valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def moeda_usd(valor):
    if valor is None:
        return "—"
    return f"US$ {valor:,.2f}"


def exibir_produtos(produtos, titulo, limite=3):
    st.markdown(f"#### {titulo}")

    if not produtos:
        st.info("Nenhum produto encontrado para os filtros selecionados.")
        return

    for inicio in range(0, min(len(produtos), limite), 3):
        colunas = st.columns(3)

        for coluna, produto in zip(
            colunas,
            produtos[inicio:inicio + 3],
        ):
            with coluna:
                with st.container(border=True):
                    imagem = produto.get("image_url")

                    if imagem:
                        try:
                            st.image(imagem, width=150)
                        except Exception:
                            st.caption("Imagem indisponível")

                    st.write(f"**{produto.get('nome', 'Produto')}**")

                    if produto.get("acabamento"):
                        st.caption(
                            f"Acabamento: {produto['acabamento']}"
                        )

                    if produto.get("retorno_total_pct") is not None:
                        st.metric(
                            "Retorno em BRL",
                            f"{produto['retorno_total_pct']:.2f}%"
                        )

                    elif produto.get("retorno_acumulado_pct") is not None:
                        st.metric(
                            "Retorno acumulado",
                            f"{produto['retorno_acumulado_pct']:.2f}%"
                        )

                    if produto.get("volatilidade_diaria_pct") is not None:
                        st.caption(
                            "Volatilidade diária: "
                            f"{produto['volatilidade_diaria_pct']:.2f}%"
                        )

                    if produto.get("market_price_brl") is not None:
                        st.caption(
                            f"Preço: {moeda_brl(produto['market_price_brl'])}"
                        )

                    url = produto.get("url")

                    if url:
                        st.markdown(
                            f"[Ver produto no TCGPlayer]({url})"
                        )
