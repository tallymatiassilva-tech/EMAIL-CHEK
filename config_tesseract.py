"""Grava TESSERACT_CMD no config.py, para nao depender do PATH.

POR QUE
  pytesseract procura tesseract.exe no PATH do Windows. Se o Tesseract
  estiver instalado em Program Files, o PATH pode nao incluir a pasta, e
  qualquer script que use OCR falha com "tesseract is not installed".
  O app funciona porque o ocr_engine.py aponta o executavel por conta
  propria. Esta mudanca centraliza esse caminho no config.

O QUE FAZ
  1. descobre o caminho real do tesseract.exe, nesta ordem:
       --caminho informado na linha de comando
       TESSERACT_CMD ja existente no config
       caminho literal encontrado no ocr_engine.py
       instalacoes padrao em Program Files e LOCALAPPDATA
       pasta Tesseract-OCR dentro do projeto
       shutil.which (PATH)
  2. grava TESSERACT_CMD no config.py, logo apos os caminhos existentes
  3. insere no ocr_engine.py um bloco guardado que aplica esse caminho
     antes de qualquer OCR, sem quebrar se o config nao tiver a constante
  4. valida os dois arquivos por AST
  5. confirma que pytesseract passa a achar o motor

IDEMPOTENTE
  Se TESSERACT_CMD ja existir no config, nao duplica. Se o bloco ja
  existir no ocr_engine, nao duplica.

USO
  python config_tesseract.py                        # mostra, nao grava
  python config_tesseract.py --aplicar              # grava, com backup
  python config_tesseract.py --caminho "C:\\...\\tesseract.exe" --aplicar
"""
import ast
import os
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

APLICAR = "--aplicar" in sys.argv

CAMINHO_FORCADO = None
for i, a in enumerate(sys.argv):
    if a == "--caminho" and i + 1 < len(sys.argv):
        CAMINHO_FORCADO = sys.argv[i + 1]

CFG = Path("config.py")
OCR = Path("ocr_engine.py")


def linha(c="-", n=72):
    print(c * n)


# ================================================================ 1
print()
linha("=")
print("1. PROCURA DO tesseract.exe")
linha("=")

candidatos = []

if CAMINHO_FORCADO:
    candidatos.append(("argumento --caminho", CAMINHO_FORCADO))

if CFG.is_file():
    txt_cfg = CFG.read_text(encoding="utf-8-sig")
    m = re.search(r'^TESSERACT_CMD\s*=\s*r?["\']([^"\']+)["\']',
                  txt_cfg, re.M)
    if m:
        candidatos.append(("ja no config.py", m.group(1)))

if OCR.is_file():
    txt_ocr = OCR.read_text(encoding="utf-8-sig")
    for m in re.finditer(r'["\']([A-Za-z]:\\[^"\']*tesseract\.exe)["\']',
                         txt_ocr, re.I):
        candidatos.append(("ocr_engine.py", m.group(1)))
        break
    for m in re.finditer(r"tesseract_cmd\s*=\s*([^\n#]+)", txt_ocr):
        bruto = m.group(1).strip()
        print("  ocr_engine define: tesseract_cmd = %s" % bruto[:70])

candidatos += [
    ("Program Files", r"C:\Program Files\Tesseract-OCR\tesseract.exe"),
    ("Program Files (x86)",
     r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"),
    ("LOCALAPPDATA",
     os.path.expandvars(
         r"%LOCALAPPDATA%\Programs\Tesseract-OCR\tesseract.exe")),
    ("projeto/Tesseract-OCR",
     str(Path.cwd() / "Tesseract-OCR" / "tesseract.exe")),
    ("PATH", shutil.which("tesseract") or ""),
]

ESCOLHIDO = None
vistos = set()
for origem, c in candidatos:
    if not c or c in vistos:
        continue
    vistos.add(c)
    ok = Path(c).is_file()
    print("  %-22s %-56s %s" % (origem, c[:56], "SIM" if ok else "nao"))
    if ok and ESCOLHIDO is None:
        ESCOLHIDO = c

if not ESCOLHIDO:
    print()
    print("  Nao encontrei tesseract.exe.")
    print("  Informe o caminho:")
    print('    python config_tesseract.py --caminho "C:\\...\\tesseract.exe"')
    raise SystemExit(1)

print()
print("  ESCOLHIDO: %s" % ESCOLHIDO)

# ================================================================ 2
print()
linha("=")
print("2. PLANO")
linha("=")

partes = []

# ---- config.py
cfg_novo = None
if not CFG.is_file():
    print("  config.py nao encontrado. Nada sera gravado.")
else:
    txt_cfg = CFG.read_text(encoding="utf-8-sig")
    if re.search(r"^TESSERACT_CMD\s*=", txt_cfg, re.M):
        print("  config.py              : TESSERACT_CMD ja existe, pulando")
    else:
        arv = ast.parse(txt_cfg)
        alvo = None
        for n in arv.body:
            if isinstance(n, ast.Assign) and n.targets:
                nome = getattr(n.targets[0], "id", "")
                if nome.startswith("PASTA_") or nome in ("DB_PATH", "BASE_DIR"):
                    alvo = n
        if alvo is None:
            for n in arv.body:
                if isinstance(n, ast.Assign) and n.targets:
                    alvo = n
        if alvo is None:
            print("  config.py              : sem ponto seguro para inserir")
        else:
            bloco = [
                "",
                "# Caminho do executavel do Tesseract, gravado por config_tesseract.py.",
                "# Sem isso, pytesseract procura tesseract.exe no PATH e falha quando",
                "# o programa esta instalado fora dele.",
                'TESSERACT_CMD = r"%s"' % ESCOLHIDO,
            ]
            ls = txt_cfg.splitlines()
            novo = (ls[:alvo.end_lineno] + bloco + ls[alvo.end_lineno:])
            cfg_novo = "\n".join(novo) + ("\n" if txt_cfg.endswith("\n") else "")
            print("  config.py              : TESSERACT_CMD apos %r (linha %d)"
                  % (getattr(alvo.targets[0], "id", "?"), alvo.end_lineno))
            partes.append(("config.py", cfg_novo))

# ---- ocr_engine.py
ocr_novo = None
if not OCR.is_file():
    print("  ocr_engine.py          : nao encontrado, pulando")
else:
    txt_ocr = OCR.read_text(encoding="utf-8-sig")
    if "_TESSERACT_CMD_CFG" in txt_ocr:
        print("  ocr_engine.py          : bloco ja existe, pulando")
    else:
        arv = ast.parse(txt_ocr)
        ancora = None
        for n in arv.body:
            if isinstance(n, (ast.Import, ast.ImportFrom)):
                nomes = []
                if isinstance(n, ast.Import):
                    nomes = [a.name for a in n.names]
                else:
                    nomes = [n.module or ""]
                if any("pytesseract" in x for x in nomes):
                    ancora = n
                    break
        if ancora is None:
            for n in arv.body:
                if isinstance(n, (ast.Import, ast.ImportFrom)):
                    ancora = n
        if ancora is None:
            print("  ocr_engine.py          : sem ancora de import")
        else:
            guarda = [
                "",
                "# Aplica o caminho do Tesseract definido em config.",
                "# pytesseract sozinho procura tesseract.exe no PATH; se o programa",
                "# estiver fora dele, o OCR falha. Se a constante nao existir no",
                "# config, ou o arquivo nao estiver no disco, nada muda.",
                "try:",
                "    from config import TESSERACT_CMD as _TESSERACT_CMD_CFG",
                "except Exception:",
                "    _TESSERACT_CMD_CFG = None",
                "if _TESSERACT_CMD_CFG:",
                "    try:",
                "        from pathlib import Path as _TessPath",
                "        if _TessPath(_TESSERACT_CMD_CFG).is_file():",
                "            import pytesseract as _tess_pt",
                "            _tess_pt.pytesseract.tesseract_cmd = _TESSERACT_CMD_CFG",
                "    except Exception:",
                "        pass",
            ]
            ls = txt_ocr.splitlines()
            novo = (ls[:ancora.end_lineno] + guarda + ls[ancora.end_lineno:])
            ocr_novo = "\n".join(novo) + ("\n" if txt_ocr.endswith("\n") else "")
            print("  ocr_engine.py          : bloco apos import na linha %d"
                  % ancora.end_lineno)
            partes.append(("ocr_engine.py", ocr_novo))

if not partes:
    print()
    print("  Nada a gravar: ja aplicado ou sem ponto seguro.")
    raise SystemExit(0)

# ================================================================ 3
print()
linha("=")
print("3. VALIDACAO")
linha("=")

for nome, conteudo in partes:
    try:
        ast.parse(conteudo)
        print("  %-16s sintaxe ok" % nome)
    except SyntaxError as e:
        print("  %-16s ERRO linha %s: %s" % (nome, e.lineno, e.msg))
        raise SystemExit("NAO GRAVADO")

if cfg_novo:
    arv = ast.parse(cfg_novo)
    achou = False
    for n in arv.body:
        if isinstance(n, ast.Assign):
            if getattr(n.targets[0], "id", "") == "TESSERACT_CMD":
                achou = True
    print("  %-16s TESSERACT_CMD no nivel do modulo: %s"
          % ("config.py", "ok" if achou else "FALHOU"))
    if not achou:
        raise SystemExit("NAO GRAVADO")

if ocr_novo:
    if "tesseract_cmd = _TESSERACT_CMD_CFG" not in ocr_novo:
        raise SystemExit("NAO GRAVADO: guarda nao ficou no ocr_engine")
    if "except Exception:" not in ocr_novo:
        raise SystemExit("NAO GRAVADO: guarda sem protecao")
    print("  %-16s guarda protegida: ok" % "ocr_engine.py")

if not APLICAR:
    print()
    print("dry-run: nada gravado. Para aplicar:")
    print("  python config_tesseract.py --aplicar")
    raise SystemExit(0)

# ================================================================ 4
stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
for nome, conteudo in partes:
    alvo = Path(nome)
    bak = alvo.with_suffix(".py.bak_tess_%s" % stamp)
    shutil.copy2(alvo, bak)
    alvo.write_text(conteudo, encoding="utf-8")
    print()
    print("GRAVADO %s  backup: %s" % (nome, bak.name))

# ================================================================ 5
print()
linha("=")
print("4. VERIFICACAO")
linha("=")

import importlib
import config
importlib.reload(config)
valor = getattr(config, "TESSERACT_CMD", None)
print("  config.TESSERACT_CMD : %r" % valor)
print("  arquivo existe       : %s"
      % ("SIM" if valor and Path(valor).is_file() else "NAO"))

try:
    import pytesseract
    pytesseract.pytesseract.tesseract_cmd = valor
    print("  versao do motor      : %s" % pytesseract.get_tesseract_version())
    print("  idiomas              : %s"
          % ", ".join(pytesseract.get_languages(config="")))
except Exception as e:
    print("  falha ao consultar   : %s: %s" % (type(e).__name__, e))

print()
print("Pronto. Qualquer script novo pode fazer:")
print("    from config import TESSERACT_CMD")
print("    pytesseract.pytesseract.tesseract_cmd = TESSERACT_CMD")
