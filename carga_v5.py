# carga_v5.py — popula reembolsos_v5.db a partir das pastas de remessa.
# Padrao: simulacao. Nao grava nada sem --executar.
#   python carga_v5.py --schema              -> estrutura + colunas NOT NULL
#   python carga_v5.py                       -> simula registro de arquivos
#   python carga_v5.py --executar            -> grava registro (rapido)
#   python carga_v5.py --extrair --limite 5  -> simula extracao de 5 remessas
#   python carga_v5.py --executar --extrair  -> grava registro + extracao
import argparse
import hashlib
import sqlite3
import sys
import time
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
BANCO = RAIZ / "reembolsos_v5.db"
BASE = RAIZ / "data" / "Reembolsos"

IGNORAR_PASTAS = {"_duplicados_quarentena"}
EXT_DOC = {".pdf", ".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp"}
EXT_PLANILHA = {".xlsx", ".xls", ".csv"}

CAMPOS_VALOR = {
    "valor_guia",
    "valor_pago_jadlog",
    "valor_reembolso",
    "valor_reembolso_esperado",
}
CAMPOS_DATA = {
    "data_vencimento",
    "data_emissao",
    "data_pagamento_jadlog",
    "data_reembolso",
    "data_pagamento",
}
# Chaves que nao sao campo de documento: sao metadados da extracao.
META = {"texto", "_rotulos", "estados", "completo", "formato", "confianca", "tipo"}

# Nomes canonicos devolvidos por document_classifier.classificar()
TIPO_GUIA = "GUIA_FISCAL"
TIPO_JADLOG = "COMPROVANTE_JADLOG"
TIPO_REEMBOLSO = "COMPROVANTE_REEMBOLSO"
TIPO_DESCONHECIDO = "DOCUMENTO_DESCONHECIDO"

# arquivo.tipo_documento e NOT NULL sem default. O registro nasce com este
# marcador e a Fase 2 troca pelo tipo real da classificacao. Sem ele o
# INSERT falha com "NOT NULL constraint failed: arquivo.tipo_documento".
TIPO_PENDENTE = "PENDENTE"

ALIAS_GUIA = {TIPO_GUIA, "GUIA"}
ALIAS_JADLOG = {TIPO_JADLOG, "COMP_JADLOG"}
ALIAS_REEMBOLSO = {TIPO_REEMBOLSO, "COMP_CLIENTE"}

# Evita repetir o mesmo aviso de coluna obrigatoria a cada arquivo.
_avisos = set()


# ----------------------------------------------------------- utilidades
def agora() -> str:
    return datetime.now().isoformat(timespec="seconds")


def sha256(caminho: Path) -> str:
    h = hashlib.sha256()
    with open(caminho, "rb") as f:
        for bloco in iter(lambda: f.read(1024 * 256), b""):
            h.update(bloco)
    return h.hexdigest()


def colunas(con, tabela: str) -> set:
    return {r["name"] for r in con.execute(f'PRAGMA table_info("{tabela}")')}


def obrigatorias_sem_default(con, tabela: str) -> set:
    """Colunas NOT NULL sem default: precisam receber valor no INSERT."""
    return {
        r["name"]
        for r in con.execute(f'PRAGMA table_info("{tabela}")')
        if r["notnull"] and r["dflt_value"] is None and not r["pk"]
    }


def inserir(con, tabela: str, dados: dict, substituir: bool = False):
    """Insere apenas as colunas que existem de fato na tabela.

    substituir=True usa INSERT OR REPLACE, necessario em arquivo_campo,
    cuja chave primaria e composta (arquivo_id, campo). Nao use em
    remessa: o OR REPLACE apagaria status_manual e observacao.

    Antes de executar, confere se alguma coluna NOT NULL sem default
    ficou de fora. Sem essa checagem o erro real do SQLite e apenas
    "NOT NULL constraint failed", sem dizer qual campo faltou.
    """
    cols = colunas(con, tabela)
    usar = {k: v for k, v in dados.items() if k in cols and v is not None}

    faltando = obrigatorias_sem_default(con, tabela) - set(usar)
    if faltando:
        chave = (tabela, tuple(sorted(faltando)))
        if chave not in _avisos:
            _avisos.add(chave)
            print(
                f"    AVISO: {tabela} exige valor em "
                f"{', '.join(sorted(faltando))} — linha ignorada"
            )
        return None

    if not usar:
        return None

    marcas = ",".join("?" * len(usar))
    verbo = "INSERT OR REPLACE" if substituir else "INSERT"
    sql = f'{verbo} INTO "{tabela}" ({",".join(usar)}) VALUES ({marcas})'
    return con.execute(sql, list(usar.values())).lastrowid


def atualizar(con, tabela: str, chave_col: str, chave_val, dados: dict):
    cols = colunas(con, tabela)
    usar = {k: v for k, v in dados.items() if k in cols and v is not None}
    if not usar:
        return 0
    sets = ",".join(f"{k}=?" for k in usar)
    sql = f'UPDATE "{tabela}" SET {sets} WHERE {chave_col}=?'
    return con.execute(sql, list(usar.values()) + [chave_val]).rowcount


def centavos(valor):
    if valor is None:
        return None
    try:
        return int(round(float(valor) * 100))
    except (TypeError, ValueError):
        return None


def id_por_chave(con, chave: str):
    linha = con.execute("SELECT id FROM arquivo WHERE chave = ?", (chave,)).fetchone()
    return linha["id"] if linha else None


def remessas_na_base():
    if not BASE.is_dir():
        sys.exit(f"Pasta nao encontrada: {BASE}")
    return [
        p for p in sorted(BASE.iterdir()) if p.is_dir() and p.name not in IGNORAR_PASTAS
    ]


def documentos_da_pasta(pasta: Path):
    docs, planilhas = [], []
    for f in sorted(pasta.iterdir()):
        if not f.is_file():
            continue
        if f.name.startswith(".") or f.name.startswith("~$"):
            continue
        ext = f.suffix.lower()
        if ext in EXT_DOC:
            docs.append(f)
        elif ext in EXT_PLANILHA:
            planilhas.append(f)
    return docs, planilhas


# ----------------------------------------------------------- leitura
def carregar_modulos():
    try:
        from document_classifier import classificar
        from pdf_reader import extrair_por_tipo
    except Exception as e:
        sys.exit(f"ERRO ao importar os modulos de leitura: {e}")
    return classificar, extrair_por_tipo


def tipo_do_arquivo(classificar, caminho: Path):
    try:
        tipo, confianca = classificar(caminho)
        return tipo, confianca
    except Exception as e:
        print(f"    aviso: falha ao classificar {caminho.name}: {e}")
        return TIPO_DESCONHECIDO, 0.0


# ----------------------------------------------------------- fase 1
def registrar(con, pastas, executar: bool):
    print("=== FASE 1: REGISTRO DE ARQUIVOS ===")
    total_novos = total_dup = total_cam = erros = 0
    inicio = time.time()

    for i, pasta in enumerate(pastas, 1):
        docs, planilhas = documentos_da_pasta(pasta)
        novos = dup = cam = 0

        try:
            for f in docs + planilhas:
                chave = sha256(f)
                arquivo_id = id_por_chave(con, chave)

                if arquivo_id:
                    dup += 1
                elif executar:
                    arquivo_id = inserir(
                        con,
                        "arquivo",
                        {
                            "chave": chave,
                            "tipo_documento": TIPO_PENDENTE,
                            "nome_original": f.name,
                            "tamanho_bytes": f.stat().st_size,
                            "data_criacao": agora(),
                        },
                    )
                    novos += 1
                else:
                    novos += 1
                    continue

                if not executar or not arquivo_id:
                    continue

                ja = con.execute(
                    "SELECT 1 FROM arquivo_caminho "
                    "WHERE arquivo_id = ? AND caminho = ?",
                    (arquivo_id, str(f)),
                ).fetchone()
                if not ja:
                    inserir(
                        con,
                        "arquivo_caminho",
                        {
                            "arquivo_id": arquivo_id,
                            "caminho": str(f),
                            "numero_remessa": pasta.name,
                            "data_visto": agora(),
                        },
                    )
                    cam += 1

            if executar:
                con.commit()

        except (sqlite3.Error, OSError) as e:
            # Uma pasta com problema nao pode derrubar as 816.
            if executar:
                con.rollback()
            erros += 1
            novos = dup = cam = 0
            print(f"  [{i}/{len(pastas)}] {pasta.name}: ERRO {e}")
            continue

        total_novos += novos
        total_dup += dup
        total_cam += cam
        print(
            f"  [{i}/{len(pastas)}] {pasta.name}: "
            f"{len(docs)} doc, {len(planilhas)} plan, "
            f"{novos} novo(s), {dup} repetido(s), {cam} caminho(s)"
        )

    dur = time.time() - inicio
    print(f"\nArquivos novos: {total_novos}")
    print(f"Ja existiam (mesmo hash): {total_dup}")
    print(f"Caminhos gravados: {total_cam}")
    if erros:
        print(f"Pastas com erro: {erros}")
    print(f"Tempo: {dur:.1f}s")


# ----------------------------------------------------------- fase 2
def extrair(con, pastas, executar: bool, limite=None):
    classificar, extrair_por_tipo = carregar_modulos()

    print("\n=== FASE 2: EXTRACAO DE CAMPOS ===")
    if limite:
        pastas = pastas[:limite]
        print(f"Limitado a {len(pastas)} remessa(s)\n")

    inicio = time.time()
    ok = falha = sem_doc = erros = 0

    for i, pasta in enumerate(pastas, 1):
        docs, _ = documentos_da_pasta(pasta)
        if not docs:
            sem_doc += 1
            continue

        t0 = time.time()
        numero_nf = None
        ids = {}
        campos_gravados = 0

        try:
            for f in docs:
                tipo, _conf = tipo_do_arquivo(classificar, f)
                try:
                    arquivo_id = id_por_chave(con, sha256(f))
                except OSError as e:
                    print(f"    falha ao ler {f.name}: {e}")
                    falha += 1
                    continue

                if executar and arquivo_id:
                    atualizar(
                        con, "arquivo", "id", arquivo_id, {"tipo_documento": tipo}
                    )

                try:
                    dados = extrair_por_tipo(f, tipo)
                except Exception as e:
                    print(f"    falha na extracao de {f.name}: {e}")
                    falha += 1
                    continue

                confianca_doc = dados.get("confianca")

                for campo, valor in dados.items():
                    if campo in META or valor is None:
                        continue

                    registro_campo = {
                        "arquivo_id": arquivo_id,
                        "campo": campo,
                        "confianca": confianca_doc,
                    }
                    if campo in CAMPOS_VALOR:
                        registro_campo["valor_num"] = centavos(valor)
                    elif campo in CAMPOS_DATA:
                        registro_campo["valor_data"] = str(valor)
                    else:
                        registro_campo["valor_texto"] = str(valor)

                    if executar and arquivo_id:
                        # chave primaria composta (arquivo_id, campo)
                        inserir(con, "arquivo_campo", registro_campo, substituir=True)
                        campos_gravados += 1

                    if campo == "numero_nf" and not numero_nf:
                        numero_nf = str(valor)

                if tipo in ALIAS_GUIA:
                    ids["guia"] = arquivo_id
                elif tipo in ALIAS_JADLOG:
                    ids["jadlog"] = arquivo_id
                elif tipo in ALIAS_REEMBOLSO:
                    ids["reembolso"] = arquivo_id

            if executar:
                existe = con.execute(
                    "SELECT 1 FROM remessa WHERE numero_remessa = ?",
                    (pasta.name,),
                ).fetchone()
                if not existe:
                    inserir(
                        con,
                        "remessa",
                        {
                            "numero_remessa": pasta.name,
                            "numero_nf": numero_nf,
                            "guia_arquivo_id": ids.get("guia"),
                            "jadlog_arquivo_id": ids.get("jadlog"),
                            "data_criacao": agora(),
                            "data_atualizacao": agora(),
                        },
                    )
                con.commit()

        except sqlite3.Error as e:
            if executar:
                con.rollback()
            erros += 1
            print(f"  [{i}/{len(pastas)}] {pasta.name}: ERRO {e}")
            continue

        ok += 1
        print(
            f"  [{i}/{len(pastas)}] {pasta.name}: "
            f"{len(docs)} doc, {campos_gravados} campo(s), "
            f"{time.time() - t0:.1f}s"
        )

    dur = time.time() - inicio
    print(f"\nRemessas processadas: {ok}")
    print(f"Remessas sem documento: {sem_doc}")
    print(f"Falhas de extracao: {falha}")
    if erros:
        print(f"Remessas com erro de gravacao: {erros}")
    print(f"Tempo total: {dur:.1f}s")
    if ok:
        print(f"Media por remessa: {dur / ok:.1f}s")


# ----------------------------------------------------------- schema
def mostrar_schema(con):
    print(f"Banco: {BANCO}\n")
    for tipo in ("table", "view"):
        linhas = con.execute(
            "SELECT name FROM sqlite_master "
            "WHERE type = ? AND name NOT LIKE 'sqlite_%' ORDER BY name",
            (tipo,),
        ).fetchall()
        print(f"=== {tipo.upper()} ({len(linhas)}) ===")
        for (nome,) in linhas:
            cols = list(con.execute(f'PRAGMA table_info("{nome}")'))
            print(f"\n  {nome}")
            if cols:
                print(f"    colunas: {', '.join(c['name'] for c in cols)}")
            if tipo == "table":
                obrig = [
                    c["name"]
                    for c in cols
                    if c["notnull"] and c["dflt_value"] is None and not c["pk"]
                ]
                if obrig:
                    print(f"    NOT NULL sem default: {', '.join(obrig)}")
        print()


# ----------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--executar", action="store_true", help="grava no banco (padrao: simula)"
    )
    ap.add_argument("--extrair", action="store_true", help="fase 2: extrai campos")
    ap.add_argument(
        "--limite",
        type=int,
        default=None,
        help="limita a extracao as N primeiras remessas",
    )
    ap.add_argument(
        "--schema", action="store_true", help="mostra a estrutura real do banco e sai"
    )
    args = ap.parse_args()

    if not BANCO.is_file():
        sys.exit("Banco v5 nao encontrado. Rode criar_v5.py primeiro.")

    con = sqlite3.connect(BANCO)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")

    try:
        if args.schema:
            mostrar_schema(con)
            return

        pastas = remessas_na_base()

        print(f"{'EXECUCAO' if args.executar else 'SIMULACAO'}")
        print(f"Remessas na base: {len(pastas)}\n")

        # O limite vale apenas para a extracao. O registro sempre percorre
        # todas as pastas, senao os arquivos das remessas restantes ficam
        # sem registro em arquivo/arquivo_caminho.
        registrar(con, pastas, args.executar)

        if args.extrair:
            extrair(con, pastas, args.executar, args.limite)
        else:
            print("\nExtracao nao solicitada. Para extrair campos:")
            print("  python carga_v5.py --extrair --limite 5     (simula 5)")
            print("  python carga_v5.py --executar --extrair     (grava tudo)")

        if not args.executar:
            print("\nSimulacao: nada foi gravado no banco.")
    finally:
        con.close()


if __name__ == "__main__":
    main()
