# diagnostico_v5.py — diagnostico completo e SOMENTE LEITURA do reembolsos_v5.db.
# Nao apaga, nao move, nao grava nada. Trava o banco em modo leitura.
#   python diagnostico_v5.py
#   python diagnostico_v5.py --csv diagnostico.csv
import argparse
import csv
import re
import sqlite3
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
BANCO = RAIZ / "reembolsos_v5.db"

LADO_ICONE = 500  # px: abaixo disso nao e pagina digitalizada
LADO_PAGINA = 1000  # px: acima disso e pagina
BYTES_PEQUENO = 20_000  # documento real raramente fica abaixo disso


def humano(n):
    if not n:
        return "0 B"
    n = float(n)
    for u in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.0f} {u}" if u == "B" else f"{n:.1f} {u}"
        n /= 1024
    return f"{n:.1f} TB"


def reais(cent):
    if cent is None:
        return "—"
    s = f"{cent / 100:,.2f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def tipo_real(caminho):
    """Tipo pelos bytes iniciais. Extensao nao e considerada."""
    try:
        with open(caminho, "rb") as f:
            cab = f.read(32)
    except OSError:
        return "ILEGIVEL"
    if cab.startswith(b"%PDF"):
        return "PDF"
    if cab.startswith(b"\x89PNG"):
        return "PNG"
    if cab.startswith(b"\xff\xd8\xff"):
        return "JPEG"
    if cab[:4] in (b"II*\x00", b"MM\x00*"):
        return "TIFF"
    if cab.startswith(b"RIFF") and cab[8:12] == b"WEBP":
        return "WEBP"
    if cab.startswith(b"GIF8"):
        return "GIF"
    if cab.startswith(b"BM"):
        return "BMP"
    if cab.startswith(b"PK\x03\x04"):
        return "ZIP/OOXML"
    return "OUTRO"


def dimensoes(caminho, tipo):
    try:
        from PIL import Image

        with Image.open(caminho) as im:
            return im.size
    except Exception:
        pass
    if tipo == "PNG":  # IHDR, sem depender de PIL
        try:
            with open(caminho, "rb") as f:
                f.seek(16)
                return (
                    int.from_bytes(f.read(4), "big"),
                    int.from_bytes(f.read(4), "big"),
                )
        except OSError:
            pass
    return None


def paginas_pdf(caminho):
    """Estimativa por contagem de /Type /Page. Nao e leitor de PDF."""
    try:
        dados = caminho.read_bytes()
    except OSError:
        return None
    return len(re.findall(rb"/Type\s*/Page[^s]", dados)) or None


def decidir(n_campos, caminho, tamanho):
    """Decide pelo CONTEUDO. Nenhuma regra usa nome de arquivo."""
    tipo = tipo_real(caminho)
    ev = {"tipo": tipo, "dimensoes": None, "paginas": None, "motivo": ""}

    if tipo == "ILEGIVEL":
        ev["motivo"] = "arquivo ilegivel"
        return "revisar", ev
    if n_campos > 0:
        ev["motivo"] = f"{n_campos} campo(s) extraido(s)"
        return "documento", ev
    if tipo == "PDF":
        p = paginas_pdf(caminho)
        ev["paginas"] = p
        if p and p >= 2:
            ev["motivo"] = f"PDF de {p} paginas"
            return "documento", ev
        ev["motivo"] = "PDF de 1 pagina sem campo"
        return "revisar", ev
    if tipo in ("PNG", "JPEG", "TIFF", "WEBP", "GIF", "BMP"):
        d = dimensoes(caminho, tipo)
        ev["dimensoes"] = d
        if d and max(d) >= LADO_PAGINA:
            ev["motivo"] = f"imagem {d[0]}x{d[1]}"
            return "documento", ev
        if tamanho < BYTES_PEQUENO and (not d or max(d) < LADO_ICONE):
            ev["motivo"] = humano(tamanho) + (f", {d[0]}x{d[1]}" if d else "")
            return "residuo", ev
        ev["motivo"] = f"{humano(tamanho)}, dimensao ambigua"
        return "revisar", ev
    ev["motivo"] = f"{tipo} sem campo extraido"
    return "revisar", ev


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", metavar="ARQ")
    args = ap.parse_args()

    if not BANCO.is_file():
        sys.exit(f"Banco nao encontrado: {BANCO}")

    con = sqlite3.connect(BANCO)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA query_only = ON")

    print(f"Banco: {BANCO.name}\n")

    # ---------------------------------------------------- 1. estado
    print("=== 1. ESTADO ===")
    for t in (
        "arquivo",
        "arquivo_caminho",
        "arquivo_campo",
        "remessa",
        "comprovante",
        "comprovante_remessa",
    ):
        print(f"  {t:20} {con.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0]}")
    print()
    for r in con.execute(
        "SELECT tipo_documento, COUNT(*) n FROM arquivo GROUP BY 1 ORDER BY n DESC"
    ):
        print(f"  {str(r['tipo_documento']):26} {r['n']}")

    pendentes = con.execute(
        "SELECT COUNT(*) FROM arquivo WHERE tipo_documento = 'PENDENTE'"
    ).fetchone()[0]
    if pendentes:
        print(
            f"\n  ATENCAO: {pendentes} arquivo(s) em PENDENTE — "
            f"a extracao nao terminou."
        )

    # caminhos por arquivo, usados nas secoes seguintes
    caminhos = {}
    for r in con.execute(
        "SELECT arquivo_id, numero_remessa, caminho FROM arquivo_caminho"
    ):
        caminhos.setdefault(r["arquivo_id"], []).append(r)

    # ---------------------------------------------------- 2. cobertura
    # DISTINCT evita somar duas vezes o mesmo documento repetido na pasta.
    linhas = con.execute("""
        SELECT DISTINCT c.numero_remessa, ac.arquivo_id, ac.campo,
               ac.valor_num, ac.valor_texto
          FROM arquivo_campo ac
          JOIN arquivo_caminho c ON c.arquivo_id = ac.arquivo_id
         WHERE c.numero_remessa IS NOT NULL
    """).fetchall()

    guia, jad, ree, nf = {}, {}, {}, {}
    for r in linhas:
        p, campo = r["numero_remessa"], r["campo"]
        if campo == "valor_guia":
            guia[p] = guia.get(p, 0) + (r["valor_num"] or 0)
        elif campo == "valor_pago_jadlog":
            jad[p] = jad.get(p, 0) + (r["valor_num"] or 0)
        elif campo == "valor_reembolso":
            ree[p] = ree.get(p, 0) + (r["valor_num"] or 0)
        elif campo == "numero_nf":
            nf.setdefault(p, r["valor_texto"])

    todas = sorted(set(guia) | set(jad) | set(ree) | set(nf))
    com_ambos = [p for p in todas if p in guia and p in jad]
    div = [p for p in com_ambos if guia[p] != jad[p]]

    print("\n=== 2. COBERTURA POR REMESSA ===")
    print(f"  remessas com algum campo: {len(todas)}")
    print(f"  com valor de guia:        {len([p for p in todas if p in guia])}")
    print(f"  com valor Jadlog:         {len([p for p in todas if p in jad])}")
    print(f"  com os dois (conferivel): {len(com_ambos)}")
    print(f"  com valor de reembolso:   {len(ree)}")

    print("\n=== 3. CONFERENCIA guia x Jadlog ===")
    print(f"  conferiveis: {len(com_ambos)}")
    print(f"  iguais:      {len(com_ambos) - len(div)}")
    print(f"  divergentes: {len(div)}")
    if div:
        print("\n  remessa                NF           guia        jadlog        dif")
        for p in sorted(div, key=lambda x: -abs(guia[x] - jad[x]))[:20]:
            print(
                f"  {p:18} {str(nf.get(p, '—')):12} "
                f"{reais(guia[p]):>10}  {reais(jad[p]):>10}  "
                f"{reais(jad[p] - guia[p]):>10}"
            )

    sem_guia = [p for p in todas if p not in guia]
    sem_jad = [p for p in todas if p not in jad]
    if sem_guia:
        print(
            f"\n  sem valor de guia ({len(sem_guia)}): "
            f"{', '.join(sem_guia[:8])}{' …' if len(sem_guia) > 8 else ''}"
        )
    if sem_jad:
        print(
            f"  sem valor Jadlog ({len(sem_jad)}): "
            f"{', '.join(sem_jad[:8])}{' …' if len(sem_jad) > 8 else ''}"
        )

    # ---------------------------------------------------- 4. duplicados
    grupos = {}
    for r in con.execute("""
        SELECT c.numero_remessa, c.arquivo_id, a.nome_original,
               a.tamanho_bytes
          FROM arquivo_caminho c JOIN arquivo a ON a.id = c.arquivo_id
         WHERE c.numero_remessa IS NOT NULL
    """):
        grupos.setdefault((r["numero_remessa"], r["arquivo_id"]), []).append(r)

    internos = {k: v for k, v in grupos.items() if len(v) > 1}
    sobra = sum(len(v) - 1 for v in internos.values())
    bytes_sobra = sum(
        (len(v) - 1) * (v[0]["tamanho_bytes"] or 0) for v in internos.values()
    )

    print("\n=== 4. COPIAS IDENTICAS NA MESMA PASTA ===")
    print(f"  grupos:            {len(internos)}")
    print(f"  copias excedentes: {sobra}")
    print(f"  espaco:            {humano(bytes_sobra)}")
    for (pasta, _), itens in sorted(internos.items(), key=lambda x: -len(x[1]))[:10]:
        print(
            f"    {pasta:18} {itens[0]['nome_original'][:34]:34} "
            f"{len(itens)}x  {humano(itens[0]['tamanho_bytes'])}"
        )

    # ---------------------------------------------------- 5. triagem
    arquivos = list(
        con.execute("""
        SELECT a.id, a.nome_original, a.tamanho_bytes,
               COUNT(DISTINCT ac.campo) AS n_campos
          FROM arquivo a
          LEFT JOIN arquivo_campo ac ON ac.arquivo_id = a.id
         GROUP BY a.id
    """)
    )

    tri = {"documento": [], "revisar": [], "residuo": []}
    decididos = {}
    for r in arquivos:
        lista = caminhos.get(r["id"], [])
        amostra = next(
            (Path(c["caminho"]) for c in lista if Path(c["caminho"]).is_file()), None
        )
        if amostra is None:
            tri["revisar"].append((r, "ausente no disco", None))
            continue
        grupo, ev = decidir(r["n_campos"], amostra, r["tamanho_bytes"] or 0)
        decididos[r["id"]] = grupo
        tri[grupo].append((r, ev["motivo"], ev))

    print("\n=== 5. TRIAGEM POR CONTEUDO ===")
    for nome, titulo in (
        ("documento", "DOCUMENTO (nao tocar)"),
        ("revisar", "REVISAR (decisao humana)"),
        ("residuo", "RESIDUO (candidato a limpeza)"),
    ):
        itens = tri[nome]
        b = sum(r["tamanho_bytes"] or 0 for r, _, _ in itens)
        c = sum(len(caminhos.get(r["id"], [])) for r, _, _ in itens)
        print(f"  {titulo:32} {len(itens):5} arq  {c:5} copias  {humano(b)}")

    for nome in ("residuo", "revisar"):
        if not tri[nome]:
            continue
        print(f"\n  --- {nome.upper()} (top 12) ---")
        for r, motivo, ev in sorted(
            tri[nome], key=lambda x: -(x[0]["tamanho_bytes"] or 0)
        )[:12]:
            d = ev.get("dimensoes") if ev else None
            print(
                f"    {humano(r['tamanho_bytes']):>9}  "
                f"{ev['tipo'] if ev else '—':7}  "
                f"{f'{d[0]}x{d[1]}' if d else '—':>11}  "
                f"{r['nome_original'][:32]:32}  {motivo}"
            )

    if args.csv:
        with open(args.csv, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(
                [
                    "grupo",
                    "arquivo_id",
                    "nome_original",
                    "chave",
                    "tamanho_bytes",
                    "n_campos",
                    "motivo",
                    "caminho",
                ]
            )
            for grupo, itens in tri.items():
                for r, motivo, _ in itens:
                    for c in caminhos.get(r["id"], []):
                        w.writerow(
                            [
                                grupo,
                                r["id"],
                                r["nome_original"],
                                "",
                                r["tamanho_bytes"],
                                r["n_campos"],
                                motivo,
                                c["caminho"],
                            ]
                        )
        print(f"\nCSV: {args.csv}")

    con.close()
    print("\nSomente leitura: nada foi gravado, movido ou apagado.")


if __name__ == "__main__":
    main()
