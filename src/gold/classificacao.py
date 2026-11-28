
import re
import unicodedata


def normalizar(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", texto or "")
    texto = "".join(
        caractere
        for caractere in texto
        if not unicodedata.combining(caractere)
    )
    return " ".join(texto.lower().strip().split())


def classificar_serie(nome: str) -> str:
    nome = normalizar(nome)

    if re.match(r"^sv\d*\s*:", nome):
        return "Scarlet & Violet"

    if re.match(r"^me\d*\s*:", nome):
        return "Mega Evolution"

    return "Não classificada"


def classificar_categoria_selado(nome: str) -> str:
    nome = normalizar(nome)

    # Caixas que agrupam produtos de uma família existente.
    if "elite trainer box" in nome:
        return "Elite Trainer Box"

    if (
        "booster box" in nome
        or "half booster box" in nome
        or "enhanced booster case" in nome
    ):
        return "Booster Box"

    if "sleeved booster case" in nome:
        return "Booster Pack"

    # Bundles de boosters.
    if (
        "booster bundle" in nome
        or "booster pack art bundle" in nome
    ):
        return "Booster Bundle"

    if "booster pack" in nome:
        return "Booster Pack"

    if "blister" in nome:
        return "Blister"

    if re.search(r"\bmini tins?\b|\btins?\b", nome):
        return "Tin"

    if "build & battle" in nome or "build and battle" in nome:
        return "Build & Battle"

    if "fun pack" in nome:
        return "Fun Pack"

    # Produtos especiais da linha Mega ex Box.
    if re.search(r"\bmega\b.*\bex box(?:es)?\b", nome):
        return "Special Box"

    # Bundle promocional Costco com caixas Zapdos ex e Alakazam ex.
    if (
        "costco" in nome
        and "zapdos ex" in nome
        and "alakazam ex" in nome
    ):
        return "Collection"

    if any(
        termo in nome
        for termo in (
            "collection",
            "binder",
            "poster",
            "sticker",
            "box bundle",
        )
    ):
        return "Collection"

    return "Other"
