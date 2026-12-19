"""Le os roteadores de main.py e app.py. Somente leitura."""
import re
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def bloco(linhas, nome):
    ini = next((k for k, l in enumerate(linhas)
                if l.startswith("def %s(" % nome)), None)
    if ini is None:
        return None, None
    fim = len(linhas)
    for k in range(ini + 1, len(linhas)):
        if re.match(r"^def \w+\(", linhas[k]) or linhas[k].startswith("if __name__"):
            fim = k
            break
    return ini, fim


for arquivo, funcoes in (("main.py", ["main", "_tela_consulta"]),
                         ("app.py", ["main"])):
    p = Path(arquivo)
    print()
    print("=" * 74)
    print("ARQUIVO: %s  %s" % (arquivo, "existe" if p.is_file() else "AUSENTE"))
    print("=" * 74)
    if not p.is_file():
        continue

    texto = p.read_text(encoding="utf-8-sig")
    linhas = texto.splitlines()
    print("  linhas: %d" % len(linhas))

    todas = [l for l in linhas if re.match(r"^def \w+\(", l)]
    print("  funcoes: %d -> %s" % (
        len(todas), ", ".join(re.match(r"^def (\w+)", l).group(1)
                              for l in todas)[:110]))

    for nome in funcoes:
        ini, fim = bloco(linhas, nome)
        print()
        print("  --- def %s ---" % nome)
        if ini is None:
            print("      nao encontrado")
            continue
        print("      linhas %d-%d (%d linhas)" % (ini + 1, fim, fim - ini))
        for k in range(ini, min(fim, ini + 60)):
            print("  %4d | %s" % (k + 1, linhas[k][:92]))
        if fim - ini > 60:
            print("  ... (%d linhas restantes omitidas)" % (fim - ini - 60))

    print()
    print("  --- navegacao ---")
    for padrao, desc in [
        (r"st\.sidebar\.radio", "radio na sidebar"),
        (r"st\.segmented_control", "segmented control"),
        (r"st\.tabs\(", "abas"),
        (r"session_state\[\"tela\"\]", "session_state[tela]"),
        (r"session_state\.tela", "session_state.tela"),
        (r"st\.stop\(\)", "st.stop"),
        (r"render_tela\(", "render_tela"),
        (r"registradas\(", "registradas"),
    ]:
        achados = [k + 1 for k, l in enumerate(linhas) if re.search(padrao, l)]
        print("  %-26s %s" % (desc, achados[:8] or "nao"))

print()
print("fim. nada foi alterado.")
