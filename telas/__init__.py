"""Telas geradas a partir dos JSON desta pasta."""
import importlib
import json
from pathlib import Path

PASTA = Path(__file__).parent
CACHE = {}


def registradas(forcar=False):
    """[(ordem, id, titulo, icone, render)] lido dos JSON da pasta."""
    if CACHE and not forcar:
        return CACHE["telas"]
    itens = []
    for arq in sorted(PASTA.glob("*.json")):
        try:
            regra = json.loads(arq.read_text(encoding="utf-8"))
        except Exception as e:
            print("aviso: %s invalido (%s)" % (arq.name, e))
            continue
        ident = regra.get("id") or arq.stem
        try:
            modulo = importlib.import_module("telas.%s" % ident)
        except Exception as e:
            print("aviso: telas/%s.py nao importou (%s)" % (ident, e))
            continue
        itens.append((int(regra.get("ordem") or 50), ident,
                      regra.get("titulo", ident),
                      regra.get("icone", "📄"), modulo.render))
    itens.sort(key=lambda t: (t[0], t[1]))
    CACHE["telas"] = itens
    return itens


def renderizar(ident, container=None):
    for _, atual, _, _, render in registradas():
        if atual == ident:
            return render(container)
    raise KeyError("tela nao encontrada: %s" % ident)
