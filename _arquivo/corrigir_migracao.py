from pathlib import Path
import ast

ARQ = Path("database.py")
raw = ARQ.read_bytes()
crlf = b"\r\n" in raw
src = raw.decode("utf-8").replace("\r\n", "\n")

if "correcao manual de campo na tela" in src:
    raise SystemExit("ABORTADO: patch ja aplicado.")

A1 = "# Versão atual do schema. Incremente a cada migração nova.\nVERSAO_SCHEMA = 4\n"
N1 = "# VERSAO_SCHEMA e derivado de MIGRACOES, definido ao fim do dicionario.\n"

A2 = '"nosso_numero_jadlog": "TEXT",\n        },\n    },\n}'
N2 = '''"nosso_numero_jadlog": "TEXT",
        },
    },
    6: {
        "descricao": "correcao manual de campo na tela",
        "colunas": {"campos_manuais": "TEXT"},
    },
}

# Derivado do dicionario, nao escrito a mao.
# Com VERSAO_SCHEMA fixo em 4 e a versao 5 ja registrada em MIGRACOES,
# _migrar_colunas via "4 >= 4" e retornava sem aplicar nada: toda
# migracao nova ficava pendente para sempre em banco na versao 4.
VERSAO_SCHEMA = max(MIGRACOES)'''

for nome, a in (("A1", A1), ("A2", A2)):
    n = src.count(a)
    if n != 1:
        raise SystemExit("ABORTADO: ancora %s encontrada %dx." % (nome, n))

src = src.replace(A1, N1).replace(A2, N2)

ast.parse(src)

# Ordem obrigatoria: VERSAO_SCHEMA precisa existir antes de _migrar_colunas
# ser chamada em init_db(), e depois de MIGRACOES ser definido.
arvore = ast.parse(src)
pos_dict = next(
    i for i, n in enumerate(arvore.body)
    if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "MIGRACOES"
)
pos_versao = next(
    i for i, n in enumerate(arvore.body)
    if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "VERSAO_SCHEMA"
)
if pos_versao < pos_dict:
    raise SystemExit("ABORTADO: VERSAO_SCHEMA ficou antes de MIGRACOES.")

bak = Path("database_antes_v6.py.bak")
bak.write_bytes(raw)
ARQ.write_bytes(src.replace("\n", "\r\n" if crlf else "\n").encode("utf-8"))
print("sintaxe OK")
print("MIGRACOES[6] criada; VERSAO_SCHEMA agora deriva do dicionario.")
print("backup:", bak.name)
