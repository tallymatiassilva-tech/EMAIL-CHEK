import re
from pathlib import Path

ALVO = Path("outlook_reader.py")
raw = ALVO.read_bytes()
crlf = b"\r\n" in raw
src = raw.decode("utf-8-sig").replace("\r\n", "\n")

if "Feche e reabra o Outlook e tente de novo." in src:
    raise SystemExit("ABORTADO: mensagem ja limpa.")

pat = re.compile(
    r'(?m)^(\s*)raise OutlookIndisponivel\(f"N[^"]*conectar ao Outlook: \{e\}"\) from e\s*$'
)
m = pat.search(src)
if not m:
    raise SystemExit("ABORTADO: nao achei a linha 52 no formato esperado.")

ind = m.group(1)
novo = (
    f'{ind}logging.getLogger(__name__).exception("falha ao conectar ao Outlook")\n'
    f'{ind}raise OutlookIndisponivel(\n'
    f'{ind}    "Não foi possível falar com o Outlook. "\n'
    f'{ind}    "Feche e reabra o Outlook e tente de novo."\n'
    f'{ind}) from e'
)
src = src[:m.start()] + novo + src[m.end():]

if not re.search(r"(?m)^import logging\b", src):
    pos = re.search(r"(?m)^(?:import|from)\s+\S+", src).start()
    src = src[:pos] + "import logging\n" + src[pos:]

compile(src, "outlook_reader.py", "exec")
Path("outlook_reader_antes_msg.py.bak").write_bytes(raw)
ALVO.write_bytes(src.replace("\n", "\r\n" if crlf else "\n").encode("utf-8"))
print("OK: mensagem da tela limpa; detalhe tecnico agora vai para o log")
