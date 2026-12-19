from pathlib import Path
import pdf_reader as pr

BASE = Path(r"data\Reembolsos\18106900545290")
CASOS = [
    ("Comprovante Jadlog.pdf", "COMPROVANTE_REEMBOLSO", "A.051.BB9.66B.69F.0EA"),
    ("GILSON J C AZEVEDO2.pdf", "COMPROVANTE_JADLOG", "728E9DA9E0BA5CB9"),
]

for arq, tipo, esperado in CASOS:
    p = BASE / arq
    if not p.is_file():
        print("[!] nao encontrado:", arq)
        continue
    d = pr.extrair_por_tipo(p, tipo)
    lido = d.get("autenticacao")
    estado = (d.get("estados") or {}).get("autenticacao")
    marca = "OK " if lido == esperado else "ERRO"
    print(f"{marca} {arq}")
    print(f"     autenticacao = {lido!r}  (estado {estado})")
    print(f"     esperado     = {esperado!r}")
    print(f"     regra        = {(d.get('_rotulos') or {}).get('autenticacao')}")
    print(f"     valor        = {d.get('valor_reembolso') or d.get('valor_pago_jadlog')}")
