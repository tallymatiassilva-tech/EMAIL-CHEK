"""Ponto de restauro do projeto: salva codigo e banco antes de mexer em nada.

O QUE E SALVO
    codigo   todos os .py/.json/.toml/.ini/.cfg/.sql do projeto
             (ignora .venv, __pycache__, _backups, _quarentena e os
              antigos *_BACKUP_*, *_antes_*, *_backup_*)
    banco    copia consistente via sqlite3 backup, mesmo com o app aberto
    anexos   NAO sao copiados (base grande). Com --com-anexos fica a
             listagem em anexos_lista.csv, para comparar depois.

NADA E APAGADO
    restaurar() tira um ponto novo do estado atual antes de sobrescrever,
    entao o proprio restauro tem volta. Arquivo criado depois do ponto
    nao e removido: fica e aparece como "novo" no relatorio.

USO
    python ponto_restauro.py
    python ponto_restauro.py --nota "antes do patch outlook_reader"
    python ponto_restauro.py --listar
    python ponto_restauro.py --restaurar 20261204_170000
    python ponto_restauro.py --restaurar 20261204_170000 --aplicar
    python ponto_restauro.py --verificar
"""

import argparse
import csv
import hashlib
import json
import re
import shutil
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

RAIZ = Path(__file__).resolve().parent
BACKUPS = RAIZ / "_backups"
IGNORAR_DIR = {
    ".venv",
    "venv",
    "__pycache__",
    "_backups",
    "_quarentena",
    ".git",
    ".idea",
    ".vscode",
    "node_modules",
    "env",
}
IGNORAR_ARQ = re.compile(r"(_BACKUP_|_backup_|_antes_)", re.I)
CODE_EXT = {".py", ".json", ".toml", ".ini", ".cfg", ".sql"}


def sha(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for bloco in iter(lambda: fh.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()[:16]


def arquivos_codigo():
    out = []
    for p in RAIZ.rglob("*"):
        if not p.is_file() or p.suffix.lower() not in CODE_EXT:
            continue
        try:
            partes = p.relative_to(RAIZ).parts
        except ValueError:
            continue
        if any(x in IGNORAR_DIR for x in partes):
            continue
        if IGNORAR_ARQ.search(p.name):
            continue
        out.append(p)
    return sorted(out)


def achar_banco():
    try:
        import config

        for nome in ("DB_PATH", "BANCO", "CAMINHO_BANCO", "SQLITE_PATH"):
            v = getattr(config, nome, None)
            if not v:
                continue
            p = Path(str(v))
            if not p.is_absolute():
                p = RAIZ / p
            if p.is_file():
                return p
    except Exception:
        pass
    cand = [p for p in RAIZ.rglob("*.db") if not any(x in IGNORAR_DIR for x in p.parts)]
    return max(cand, key=lambda p: p.stat().st_size) if cand else None


def ler_config():
    out = {}
    try:
        import config

        for k in dir(config):
            if not k.isupper():
                continue
            v = getattr(config, k)
            if isinstance(v, (str, int, float, bool)) or v is None:
                out[k] = v
    except Exception as e:
        out["_erro"] = str(e)
    return out


def resumo_banco(banco):
    info = {"tabelas": {}}
    if not banco:
        return info
    try:
        with sqlite3.connect(str(banco)) as c:
            info["integridade"] = c.execute("PRAGMA integrity_check").fetchone()[0]
            nomes = [
                r[0]
                for r in c.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' "
                    "AND name NOT LIKE 'sqlite_%' ORDER BY name"
                )
            ]
            for n in nomes:
                try:
                    info["tabelas"][n] = c.execute(
                        'SELECT COUNT(*) FROM "%s"' % n
                    ).fetchone()[0]
                except Exception:
                    pass
    except Exception as e:
        info["integridade"] = "erro: %s" % e
    return info


def contar_anexos():
    try:
        from config import PASTA_ANEXOS_PADRAO
    except Exception:
        return {"pastas": None, "arquivos": None}
    base = Path(PASTA_ANEXOS_PADRAO)
    if not base.is_dir():
        return {"pastas": 0, "arquivos": 0}
    pastas = [p for p in base.iterdir() if p.is_dir()]
    n = 0
    for p in pastas:
        try:
            n += sum(1 for x in p.iterdir() if x.is_file())
        except OSError:
            pass
    return {"pastas": len(pastas), "arquivos": n}


def copiar_banco(origem: Path, destino: Path):
    destino.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(str(origem)) as src, sqlite3.connect(str(destino)) as dst:
        src.backup(dst)


def criar_ponto(nota="", com_anexos=False):
    BACKUPS.mkdir(exist_ok=True)
    pid = datetime.now().strftime("%Y%m%d_%H%M%S")
    d = BACKUPS / pid
    (d / "codigo").mkdir(parents=True, exist_ok=True)

    arqs = arquivos_codigo()
    registros = []
    for p in arqs:
        rel = p.relative_to(RAIZ)
        alvo = d / "codigo" / rel
        alvo.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, alvo)
        registros.append({"arq": str(rel), "bytes": p.stat().st_size, "sha": sha(p)})

    banco = achar_banco()
    if banco:
        copiar_banco(banco, d / "banco" / banco.name)

    meta = {
        "id": pid,
        "quando": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "nota": nota,
        "projeto": str(RAIZ),
        "python": sys.version.split()[0],
        "banco": {
            "origem": str(banco) if banco else None,
            "bytes": banco.stat().st_size if banco else 0,
            **(resumo_banco(banco)),
        },
        "config": ler_config(),
        "anexos": contar_anexos(),
        "codigo": registros,
    }
    (d / "manifest.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    if com_anexos:
        try:
            from config import PASTA_ANEXOS_PADRAO

            base = Path(PASTA_ANEXOS_PADRAO)
            with (d / "anexos_lista.csv").open(
                "w", newline="", encoding="utf-8-sig"
            ) as fh:
                w = csv.writer(fh, delimiter=";")
                w.writerow(["pasta", "arquivo", "bytes", "mtime"])
                for pasta in sorted(p for p in base.iterdir() if p.is_dir()):
                    for a in sorted(x for x in pasta.iterdir() if x.is_file()):
                        st = a.stat()
                        w.writerow([pasta.name, a.name, st.st_size, int(st.st_mtime)])
        except Exception as e:
            print("aviso: listagem de anexos falhou:", e)

    return meta


def listar():
    if not BACKUPS.is_dir():
        print("nenhum ponto ainda")
        return
    pontos = sorted(BACKUPS.iterdir())
    if not pontos:
        print("nenhum ponto ainda")
        return
    print("%-16s %-20s %6s %9s  %s" % ("id", "quando", "arqs", "banco", "nota"))
    for d in pontos:
        m = d / "manifest.json"
        if not m.is_file():
            print("%-16s (sem manifest)" % d.name)
            continue
        meta = json.loads(m.read_text(encoding="utf-8"))
        print(
            "%-16s %-20s %6d %9d  %s"
            % (
                meta["id"],
                meta["quando"],
                len(meta.get("codigo", [])),
                meta.get("banco", {}).get("bytes", 0),
                meta.get("nota", ""),
            )
        )


def restaurar(pid, aplicar):
    d = BACKUPS / pid
    man = d / "manifest.json"
    if not man.is_file():
        raise SystemExit("ponto nao encontrado: %s" % pid)
    meta = json.loads(man.read_text(encoding="utf-8"))

    mudados, faltando, iguais = [], [], 0
    for e in meta.get("codigo", []):
        p = RAIZ / e["arq"]
        if not p.is_file():
            faltando.append(e["arq"])
        elif sha(p) != e["sha"]:
            mudados.append(e["arq"])
        else:
            iguais += 1

    salvos = {e["arq"] for e in meta.get("codigo", [])}
    atuais = {str(p.relative_to(RAIZ)) for p in arquivos_codigo()}
    novos = sorted(atuais - salvos)

    print("ponto %s de %s" % (meta["id"], meta["quando"]))
    print("  iguais   : %d" % iguais)
    print("  mudados  : %d" % len(mudados))
    for a in mudados:
        print("     ", a)
    print("  faltando : %d" % len(faltando))
    for a in faltando:
        print("     ", a)
    print("  novos    : %d (nao serao removidos)" % len(novos))
    for a in novos:
        print("     ", a)

    if not mudados and not faltando:
        print("\nnada a restaurar: o codigo ja esta igual ao ponto")
        return
    if not aplicar:
        print("\nNADA FOI ALTERADO. Use --aplicar")
        return

    auto = criar_ponto("auto antes de restaurar " + pid)
    print("\nseguro do estado atual: %s" % auto["id"])

    for e in meta.get("codigo", []):
        src = d / "codigo" / e["arq"]
        dst = RAIZ / e["arq"]
        if not src.is_file():
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)

    origem_b = d / "banco"
    if origem_b.is_dir():
        for f in origem_b.glob("*.db"):
            atual = achar_banco() or (RAIZ / "data" / f.name)
            copiar_banco(f, atual)
            print("banco restaurado:", atual)

    print("\ncodigo restaurado. Rode:")
    print("  Remove-Item -Recurse -Force __pycache__ -ErrorAction SilentlyContinue")
    print("  python ponto_restauro.py --verificar")


def verificar():
    print("=" * 66)
    print("1. SINTAXE")
    print("=" * 66)
    erros = 0
    for p in arquivos_codigo():
        if p.suffix.lower() != ".py":
            continue
        try:
            compile(p.read_text(encoding="utf-8"), str(p), "exec")
        except SyntaxError as e:
            erros += 1
            print("  ERRO %s linha %s: %s" % (p.name, e.lineno, e.msg))
        except Exception as e:
            print("  ? %s: %s" % (p.name, e))
    print("  arquivos com erro de sintaxe: %d" % erros)

    print()
    print("=" * 66)
    print("2. BANCO")
    print("=" * 66)
    banco = achar_banco()
    if not banco:
        print("  banco nao encontrado")
        return
    info = resumo_banco(banco)
    print("  arquivo    : %s" % banco)
    print("  bytes      : %d" % banco.stat().st_size)
    print("  integridade: %s" % info.get("integridade"))
    for k, v in info.get("tabelas", {}).items():
        print("  %-18s %d linha(s)" % (k, v))

    try:
        with sqlite3.connect(str(banco)) as c:
            r = c.execute(
                "SELECT l.lote_id, COUNT(*), SUM(l.valor_declarado), "
                "SUM(re.valor_guia) FROM lote_remessas l "
                "JOIN reembolsos re ON re.numero_remessa=l.numero_remessa "
                "GROUP BY l.lote_id ORDER BY l.lote_id"
            ).fetchall()
        print()
        print("  fechamento por lote (qtd, declarado, guia):")
        for linha in r:
            print("    lote %-4s %s" % (linha[0], tuple(linha[1:])))
    except Exception as e:
        print("  aviso: fechamento por lote nao calculado:", e)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--nota", default="")
    ap.add_argument("--listar", action="store_true")
    ap.add_argument("--restaurar")
    ap.add_argument("--aplicar", action="store_true")
    ap.add_argument("--verificar", action="store_true")
    ap.add_argument("--com-anexos", action="store_true")
    a = ap.parse_args()

    if a.listar:
        listar()
        return
    if a.verificar:
        verificar()
        return
    if a.restaurar:
        restaurar(a.restaurar, a.aplicar)
        return

    meta = criar_ponto(a.nota, a.com_anexos)
    print("ponto criado: %s" % meta["id"])
    print("  arquivos de codigo : %d" % len(meta["codigo"]))
    print(
        "  banco              : %s (%d bytes)"
        % (meta["banco"]["origem"] or "nao encontrado", meta["banco"]["bytes"])
    )
    print("  integridade do banco: %s" % meta["banco"].get("integridade", "-"))
    print(
        "  anexos             : %s pasta(s), %s arquivo(s)"
        % (meta["anexos"]["pastas"], meta["anexos"]["arquivos"])
    )
    print("  pasta              : %s" % (BACKUPS / meta["id"]))


if __name__ == "__main__":
    main()
