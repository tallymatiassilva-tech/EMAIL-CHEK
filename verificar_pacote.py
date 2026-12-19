"""verificar_pacote.py - checagem para levar o app a outra maquina e gerar o exe.

Responde tres perguntas, em ordem de gravidade:

    BLOQUEIA  o app nao roda ou o build falha na outra maquina
    AVISO     roda, mas com defeito silencioso ou dado ruim junto
    OK        conferido

Cobre o que o verificar_exe.py nao cobre:

    1. se cada arquivo em disco e a VERSAO CORRIGIDA desta conversa, e nao
       uma copia velha - marcador ausente nao impede o build, faz o app se
       comportar como antes, em silencio;
    2. se o contrato entre os modulos fecha (o painel le simples.cnae, e
       campo ausente vira AttributeError so na hora de clicar);
    3. o que NAO deve ser copiado: .venv, __pycache__ e os caches de I.E.

Sobre os caches: sintegra_cache.json e cache_ccc.json carregam a I.E. que a
fonte devolveu sem o zero a esquerda. Varredura de 18/12/2026 achou o
defeito em MG, DF, ES, CE, PR, RS, MT e RO. Copiar esses dois arquivos leva
o dado truncado para a outra maquina, e o painel vai mostrar valor errado
com cara de certo.

Uso:
    python verificar_pacote.py
"""
import ast
import inspect
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent

OBRIGATORIOS = (
    "painel.py",
    "leitor.py",
    "sintegra.py",
    "fonte_cache.py",
    "ccc.py",
    "simples.py",
    "tipo_atividade.py",
    "corretor.py",
    "fonte_automatica.py",
    "fonte_arquivo.py",
    "ie_digito.py",
    "formatos_ie.py",
    "diagnostico.py",
    "caminhos.py",
    "tema.py",
    "mapa.json",
)

OPCIONAIS = (
    ("build.ps1", "refazer o build igual ao daqui"),
    ("requirements.txt", "instalar as dependencias"),
    ("requirements-build.txt", "dependencias so de build"),
    ("dados/ie_oficial.json", "fonte offline do modo auto"),
    ("verificar_exe.py", "checagem pos-build"),
    ("conferir_cache.py", "auditoria das I.E. em cache"),
)

# Marcadores: provam que o arquivo em disco e a versao corrigida, e nao uma
# copia anterior. Cada linha e (arquivo, trecho, o que ele garante).
MARCADORES = (
    ("painel.py", "ThreadPoolExecutor", "CCC e Simples em paralelo"),
    ("painel.py", "SONDA_TIMEOUT", "sonda de rede com timeout curto"),
    ("painel.py", "_reparos", "I.E. suspeita fora da fila de copia"),
    ("leitor.py", "localizar_mapa", "mapa.json achado fora do cwd"),
    ("leitor.py", "_escopo", "varredura por container"),
    ("ccc.py", "LARGURA_IE", "reconstrucao do zero a esquerda"),
    ("fonte_cache.py", "os.replace", "gravacao atomica do cache"),
    ("sintegra.py", "__post_init__", "reconstrucao tambem na leitura do cache"),
    ("simples.py", "cnae", "CNAE e descricao no resultado do Simples"),
    ("tipo_atividade.py", "def escolher", "recomendacao do Tipo Atividade"),
)

# Atributos de Simples que o painel le. Campo ausente vira AttributeError
# dentro de _pos_verificar, com o painel mostrando "Falhou" generico.
USADO_DO_SIMPLES = (
    "cnae",
    "cnae_descricao",
    "situacao",
    "abertura",
    "rotulo",
    "detalhe",
    "status",
    "respondida",
)

CACHES = ("dados/sintegra_cache.json", "dados/cache_ccc.json")

NAO_COPIAR = (
    ".venv",
    "__pycache__",
    ".corrompido",
    ".tmp",
    ".pyc",
    "resposta_ccc_",
    "amostras_ccc",
)

bloqueia = []
avisos = []


def texto(nome):
    try:
        return (BASE / nome).read_text(encoding="utf-8", errors="replace")
    except Exception:
        return ""


def kb(caminho):
    try:
        return caminho.stat().st_size / 1024.0
    except Exception:
        return 0.0


def campos_da_dataclass(caminho, nome_classe):
    """(campos, metodos) da dataclass, lidos pela AST.

    Pela AST e nao por import: o modulo pode depender de outro que falha ao
    importar por motivo alheio, e a checagem de contrato nao deve depender
    disso.
    """
    try:
        arvore = ast.parse(caminho.read_text(encoding="utf-8", errors="replace"))
    except Exception:
        return set(), set()
    for no in ast.walk(arvore):
        if not isinstance(no, ast.ClassDef) or no.name != nome_classe:
            continue
        campos, metodos = set(), set()
        for item in no.body:
            if isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name):
                campos.add(item.target.id)
            elif isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                metodos.add(item.name)
        return campos, metodos
    return set(), set()


def secao(titulo, numero):
    print()
    print("%d. %s" % (numero, titulo))
    print("-" * len(titulo).__add__(len(str(numero)) + 2).__mul__("-"))


print("verificando %s" % BASE)
print("python %s" % sys.version.split()[0])

# ------------------------------------------------------ 1. arquivos ------
secao("arquivos que precisam existir", 1)
for nome in OBRIGATORIOS:
    if (BASE / nome).is_file():
        print("  ok       %-24s %6.1f KB" % (nome, kb(BASE / nome)))
    else:
        print("  FALTA    %s" % nome)
        bloqueia.append("%s ausente: o app nao roda sem ele" % nome)

print()
for nome, para_que in OPCIONAIS:
    if (BASE / nome).is_file():
        print("  ok       %-24s %6.1f KB" % (nome, kb(BASE / nome)))
    else:
        print("  AVISO    %-24s (sem ele, %s)" % (nome, para_que))
        avisos.append("%s ausente: %s" % (nome, para_que))

# ------------------------------------------------- 2. versao dos modulos --
secao("versao dos modulos", 2)
for arquivo, trecho, garante in MARCADORES:
    conteudo = texto(arquivo)
    if not conteudo:
        print("  FALTA    %-16s %s" % (arquivo, garante))
        continue
    if trecho in conteudo:
        print("  ok       %-16s %s" % (arquivo, garante))
    else:
        print("  PENDENTE %-16s %s" % (arquivo, garante))
        avisos.append(
            "%s sem '%s': %s" % (arquivo, trecho, garante)
        )

# ------------------------------------------------------ 3. contrato ------
secao("contrato entre os modulos", 3)

campos, metodos = campos_da_dataclass(BASE / "simples.py", "Simples")
if not campos:
    print("  AVISO    simples.Simples nao encontrada ou nao parseavel")
    avisos.append("nao consegui ler a dataclass Simples em simples.py")
else:
    faltando = [a for a in USADO_DO_SIMPLES if a not in campos | metodos]
    if faltando:
        for nome in faltando:
            print("  BLOQUEIA simples.Simples sem %r (o painel le esse campo)" % nome)
        bloqueia.append(
            "simples.Simples sem %s: AttributeError ao clicar em Ler e verificar"
            % ", ".join(faltando)
        )
    else:
        print("  ok       simples.Simples tem os %d campos que o painel le"
              % len(USADO_DO_SIMPLES))

# tipo_atividade.escolher: o painel aceita 2 ou 3 argumentos, mas so a
# versao com tem_ie cobre o caso em que o CCC nao responde.
try:
    sys.path.insert(0, str(BASE))
    from caminhos import ancorar

    ancorar()
except Exception:
    pass

try:
    import tipo_atividade

    params = list(inspect.signature(tipo_atividade.escolher).parameters)
    if len(params) >= 3:
        print("  ok       tipo_atividade.escolher aceita tem_ie (%s)" % ", ".join(params))
    else:
        print("  AVISO    tipo_atividade.escolher com %d parametros (%s)"
              % (len(params), ", ".join(params)))
        avisos.append(
            "tipo_atividade.escolher sem tem_ie: o tipo fica '?' quando o CCC nao responde"
        )
except Exception as exc:
    print("  AVISO    nao consegui importar tipo_atividade: %s" % exc)

imports = (
    "caminhos",
    "tema",
    "leitor",
    "corretor",
    "sintegra",
    "fonte_cache",
    "fonte_automatica",
    "fonte_arquivo",
    "ccc",
    "simples",
    "ie_digito",
    "formatos_ie",
    "diagnostico",
    "tipo_atividade",
)
print()
falhou = []
for nome in imports:
    try:
        __import__(nome)
        print("  ok       import %s" % nome)
    except Exception as exc:
        print("  BLOQUEIA import %s: %s" % (nome, exc))
        falhou.append(nome)
if falhou:
    bloqueia.append("import falhou em: %s" % ", ".join(falhou))

# ---------------------------------------------------------- 4. mapa ------
secao("mapa.json", 4)
import json

try:
    dados_mapa = json.loads((BASE / "mapa.json").read_text(encoding="utf-8"))
except Exception as exc:
    print("  BLOQUEIA mapa.json ilegivel: %s" % exc)
    bloqueia.append("mapa.json ilegivel: sem ele o leitor nao sabe onde ler")
    dados_mapa = {}

if dados_mapa:
    processo = dados_mapa.get("processo", "")
    campos_mapa = dados_mapa.get("campos") or dados_mapa.get("blocos") or {}
    auto_ids = set()
    for dados_papel in campos_mapa.values():
        if isinstance(dados_papel, dict):
            auto_ids.update(a for a in dados_papel.values() if a)
    papeis = ", ".join(sorted(campos_mapa)) or "(nenhum)"
    print("  processo : %s" % (processo or "FALTA"))
    print("  papeis   : %s" % papeis)
    print("  auto_id  : %d distintos" % len(auto_ids))
    if not processo:
        bloqueia.append("mapa.json sem 'processo': o leitor nao sabe qual app abrir")
        print("  BLOQUEIA sem a chave 'processo'")
    if not campos_mapa:
        bloqueia.append("mapa.json sem 'campos'/'blocos': mapa vazio")
        print("  BLOQUEIA sem 'campos' nem 'blocos'")
    if len(auto_ids) < 20:
        print("  AVISO    so %d auto_id: o mapa parece incompleto" % len(auto_ids))
        avisos.append(
            "mapa.json com %d auto_id: se na tela de 40 for menos que 40, o ERP "
            "da outra maquina tem versao diferente" % len(auto_ids)
        )
    print()
    print("  O mapa e o unico arquivo que NAO se reconstroi: ele vem da")
    print("  inspecao do ERP. Leve-o, e na outra maquina confira no log se")
    print("  'X de N auto_id' bate com o N daqui.")

# --------------------------------------------------------- 5. dados ------
secao("dados/", 5)
pasta_dados = BASE / "dados"
if not pasta_dados.is_dir():
    print("  AVISO    dados/ nao existe; o app cria na primeira gravacao")
    avisos.append("pasta dados/ ausente: sera criada no primeiro uso")
else:
    try:
        teste = pasta_dados / ".escrita"
        teste.write_text("x", encoding="utf-8")
        teste.unlink()
        print("  ok       dados/ gravavel")
    except Exception as exc:
        print("  BLOQUEIA dados/ sem permissao de escrita: %s" % exc)
        bloqueia.append("dados/ sem permissao de escrita")

    for item in sorted(pasta_dados.iterdir()):
        marca = ""
        if item.name in [Path(c).name for c in CACHES]:
            marca = "   NAO LEVAR (pode conter I.E. truncada)"
        print("  %-34s %7.1f KB%s" % (item.name, kb(item), marca))

    if not (pasta_dados / "ie_oficial.json").is_file():
        print("  AVISO    ie_oficial.json ausente: o modo auto fica so com o CCC")
        avisos.append("dados/ie_oficial.json ausente: sem fonte offline no modo auto")

# ----------------------------------------------------- 6. nao copiar -----
secao("o que NAO deve ser copiado", 6)
achados = []
for item in BASE.rglob("*"):
    if any(p in item.name for p in NAO_COPIAR) or any(
        p in str(item.relative_to(BASE)) for p in (".venv", "__pycache__")
    ):
        achados.append(item)
if achados:
    for item in sorted(set(achados))[:14]:
        print("  excluir  %s" % item.relative_to(BASE))
    if len(set(achados)) > 14:
        print("  ... e %d outro(s)" % (len(set(achados)) - 14))
    avisos.append(
        "ha %d item(ns) de .venv/__pycache__/cache: copiar quebra o venv e leva "
        "I.E. truncada" % len(set(achados))
    )
else:
    print("  ok       nada de .venv, __pycache__, cache ou sobra")

copiaveis = [n for n in OBRIGATORIOS if (BASE / n).is_file()]
copiaveis += [n for n, _ in OPCIONAIS if (BASE / n).is_file()]
total = sum(kb(BASE / n) for n in copiaveis)
print()
print("  payload a transportar: %d arquivo(s), %.0f KB" % (len(copiaveis), total))

# ------------------------------------------------------- veredito ------
print()
print("=" * 64)
if bloqueia:
    print("BLOQUEIA O USO EM OUTRA MAQUINA: %d" % len(bloqueia))
    for item in bloqueia:
        print("  - %s" % item)
elif avisos:
    print("PODE LEVAR, COM RESSALVA: %d aviso(s)" % len(avisos))
    for item in avisos:
        print("  - %s" % item)
else:
    print("NADA BLOQUEIA: pode levar e empacotar.")
if avisos and bloqueia:
    print()
    print("AVISOS: %d" % len(avisos))
    for item in avisos:
        print("  - %s" % item)
print("=" * 64)