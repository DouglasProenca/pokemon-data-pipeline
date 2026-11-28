import argparse
import hashlib
import os
import sys
from pathlib import Path

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError
from dotenv import load_dotenv


ROOT = Path(__file__).resolve().parents[1]
SILVER_DIR = ROOT / "data" / "silver_preview"

load_dotenv(ROOT / ".env")


def sha256(conteudo: bytes) -> str:
    return hashlib.sha256(conteudo).hexdigest()


def criar_cliente_s3():
    obrigatorias = [
        "S3_ENDPOINT",
        "S3_BUCKET",
        "S3_ACCESS_KEY",
        "S3_SECRET_KEY",
    ]

    ausentes = [nome for nome in obrigatorias if not os.getenv(nome)]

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
            retries={"max_attempts": 5, "mode": "standard"},
        ),
    )


def validar_caminho(relativo: Path, group_id: str):
    partes = relativo.parts
    grupo = f"group_id={group_id}"

    if len(partes) < 3 or partes[1] != grupo:
        raise RuntimeError(f"Caminho Silver inesperado: {relativo}")

    raiz = partes[0]

    if raiz == "colecao":
        valido = partes == (raiz, grupo, "colecao.parquet")
    elif raiz == "produto":
        valido = partes == (raiz, grupo, "produto.parquet")
    elif raiz == "cambio_diario":
        valido = partes == (raiz, grupo, "cambio.parquet")
    elif raiz == "cdi_diario":
        valido = partes == (raiz, grupo, "cdi.parquet")
    elif raiz == "preco_diario":
        valido = (
            len(partes) == 4
            and partes[2].startswith("data=")
            and partes[3] == "preco.parquet"
        )
    else:
        valido = False

    if not valido:
        raise RuntimeError(f"Caminho Silver fora do contrato: {relativo}")


def objeto_existe(s3, bucket: str, chave: str) -> bool:
    try:
        s3.head_object(Bucket=bucket, Key=chave)
        return True
    except ClientError as erro:
        codigo = erro.response.get("Error", {}).get("Code", "")
        status = erro.response.get("ResponseMetadata", {}).get(
            "HTTPStatusCode"
        )

        if codigo in ("404", "NoSuchKey", "NotFound") or status == 404:
            return False

        raise


def publicar(s3, bucket: str, caminho: Path, chave: str):
    conteudo = caminho.read_bytes()
    hash_local = sha256(conteudo)

    s3.put_object(
        Bucket=bucket,
        Key=chave,
        Body=conteudo,
        ContentType="application/vnd.apache.parquet",
        Metadata={"sha256": hash_local},
    )

    remoto = s3.get_object(Bucket=bucket, Key=chave)
    conteudo_remoto = remoto["Body"].read()

    if sha256(conteudo_remoto) != hash_local:
        raise RuntimeError(f"Falha na verificação do arquivo: {chave}")

    print(f"PUBLICADO E VALIDADO: {chave}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--publicar",
        action="store_true",
        help="Autoriza o envio dos arquivos ao RustFS.",
    )
    args = parser.parse_args()

    group_id = os.getenv("TCG_GROUP_ID")

    if not group_id:
        raise RuntimeError("TCG_GROUP_ID não encontrado no .env.")

    if not SILVER_DIR.exists():
        raise RuntimeError(f"Diretório não encontrado: {SILVER_DIR}")

    arquivos = sorted(SILVER_DIR.rglob("*.parquet"))

    if not arquivos:
        raise RuntimeError("Nenhum arquivo Parquet encontrado.")

    s3 = criar_cliente_s3()
    bucket = os.getenv("S3_BUCKET")

    print("=" * 60)
    print("PUBLICAÇÃO DA CAMADA SILVER")
    print("=" * 60)
    print("Modo:", "PUBLICAÇÃO" if args.publicar else "SIMULAÇÃO")
    print("Bucket:", bucket)
    print("Arquivos encontrados:", len(arquivos))
    print()

    for caminho in arquivos:
        relativo = caminho.relative_to(SILVER_DIR)
        validar_caminho(relativo, group_id)

        chave = f"silver/{relativo.as_posix()}"
        existe = objeto_existe(s3, bucket, chave)

        situacao = "JÁ EXISTE" if existe else "NOVO"
        tamanho = caminho.stat().st_size

        print(f"[{situacao}] {chave} ({tamanho:,} bytes)")

        if args.publicar:
            publicar(s3, bucket, caminho, chave)

    print()
    if args.publicar:
        print("PUBLICAÇÃO CONCLUÍDA.")
    else:
        print("SIMULAÇÃO CONCLUÍDA. Nenhum arquivo foi enviado.")


if __name__ == "__main__":
    try:
        main()
    except Exception as erro:
        print(f"ERRO: {erro}")
        sys.exit(1)