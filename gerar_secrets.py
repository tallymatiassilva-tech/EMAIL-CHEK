"""Gera .streamlit/secrets.toml a partir do JSON da service account.

POR QUE
  A private_key precisa de \n escapado como no JSON original. Montar a
  mao com aspas triplas quebra a chave. Este script usa json.dumps nos
  valores, que gera o escape correto.

USO
  python gerar_secrets.py caminho/da/chave.json
  python gerar_secrets.py chave.json --id 1dVd8jE...
"""
import json
import sys
from pathlib import Path

ID_PADRAO = "1dVd8jEihCrejmo3C14lJTqNMR-cMryiGaaQnjTEA8UI"

if len(sys.argv) < 2:
    sys.exit("uso: python gerar_secrets.py chave.json [--id ID]")

origem = Path(sys.argv[1])
if not origem.is_file():
    sys.exit("arquivo nao encontrado: %s" % origem)

try:
    info = json.loads(origem.read_text(encoding="utf-8"))
except Exception as e:
    sys.exit("JSON invalido: %s" % e)

obrig = ["type", "project_id", "private_key", "client_email", "token_uri"]
faltando = [c for c in obrig if not info.get(c)]
if faltando:
    sys.exit("campos ausentes no JSON: %s" % ", ".join(faltando))

if "BEGIN PRIVATE KEY" not in info["private_key"]:
    sys.exit("private_key sem cabecalho PEM. Arquivo errado?")

id_planilha = ID_PADRAO
if "--id" in sys.argv:
    i = sys.argv.index("--id")
    if i + 1 < len(sys.argv):
        id_planilha = sys.argv[i + 1].strip()

destino = Path(".streamlit") / "secrets.toml"
destino.parent.mkdir(exist_ok=True)

linhas = [
    "# Credenciais da service account e ID da planilha.",
    "# NAO versionar. Adicione .streamlit/secrets.toml ao .gitignore.",
    "",
    "[planilha]",
    "id = %s" % json.dumps(id_planilha),
    "",
    "[gcp_service_account]",
]
for chave in ("type", "project_id", "private_key_id", "private_key",
              "client_email", "client_id", "auth_uri", "token_uri",
              "auth_provider_x509_cert_url", "client_x509_cert_url",
              "universe_domain"):
    if chave in info:
        linhas.append("%s = %s" % (chave, json.dumps(info[chave])))

destino.write_text("\n".join(linhas) + "\n", encoding="utf-8")

print("gravado: %s (%d bytes)" % (destino, destino.stat().st_size))
print("client_email: %s" % info["client_email"])
print("planilha: %s" % id_planilha)
print()
print("Compartilhe a planilha como Editor com esse client_email.")

# -- verificacao: o TOML tem que reabrir com a chave intacta
try:
    import tomllib
    with open(destino, "rb") as f:
        lido = tomllib.load(f)
except ImportError:
    try:
        import tomli
        with open(destino, "rb") as f:
            lido = tomli.load(f)
    except ImportError:
        lido = None

if lido:
    chave = lido["gcp_service_account"]["private_key"]
    print()
    print("verificacao TOML: ok")
    print("  quebras de linha reais na chave: %d" % chave.count("\n"))
    print("  termina com newline: %s" % chave.endswith("\n"))
    try:
        from google.oauth2.service_account import Credentials
        Credentials.from_service_account_info(dict(lido["gcp_service_account"]))
        print("  google-auth aceitou a chave: ok")
    except Exception as e:
        print("  google-auth recusou: %s" % e)
else:
    print()
    print("tomllib indisponivel (Python < 3.11). Instale tomli para validar.")
