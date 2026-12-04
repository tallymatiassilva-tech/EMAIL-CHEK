# limpar_raiz.py — move lixo da raiz para _lixeira. Nao apaga.
#   python limpar_raiz.py             (simula)
#   python limpar_raiz.py --executar  (move)

import argparse
import ast
import re
import shutil
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
LIXEIRA = RAIZ / "_lixeira"
ENTRADAS = ["app.py", "main.py", "menu_console.py"]

# .py que casam com estes prefixos sao candidatos a descarte
PREFIXOS = (
    "corrigir_",
    "debug_",
    "diagnostico_",
    "extrair_",
    "conferir_",
    "ver_",
    "teste_",
    "test_",
    "testar_",
    "limpar_",
)

# .py sem prefixo que tambem sao sobra (lista explicita)
SOLTOS = {
    "achar_classificador.py",
    "ajustar_lote.py",
    "analisar_candidatos.py",
    "auditar.py",
    "auditar_aba1.py",
    "checar_lixo.py",
    "contar_status.py",
    "criar_controle.py",
    "escolher_teste.py",
    "fila.py",
    "fila2.py",
    "listar_fora_padrao.py",
    "medir_ganho.py",
    "sem_guia.py",
    "revalidar_status.py",
    "verificar.py",
}

# nunca mover, mesmo se algum dia sairem da arvore
PROTEGIDOS = {
    "valor_tolerante.py",
    "vincular_comprovantes.py",
    "dedup_seguro.py",
    "limpar_duplicados.py",
    "revisar.py",
    "gerar_revisao_manual.py",
    "atualizar_fila.py",
    "reprocessar_lotes.py",
    "verificar_tudo.py",
    "raio_x.py",
    "limpar_valores_invalidos.py",
    "migrar.py",
    "migrar_camada.py",
    "classificar_projeto.py",
    "limpar_raiz.py",
}

# nao-.py: lista explicita
OUTROS = {
    "aba2.txt",
    "teste_simples.png",
    "email_processado_backup_teste.json",
    "planilha_teste.xlsx",
    "planilha_sem_remessa.xlsx",
    "candidatos_remessa.csv",
    "revisao_manual.csv",
    "revisao_manual.txt",
    "emails_fora_padrao.csv",
}

PADRAO_BAK = re.compile(r"\.py\.bak$", re.IGNORECASE)


def arvore_de_imports():
    locais = {p.stem: p for p in RAIZ.glob("*.py")}

    def imports_de(caminho):
        try:
            arvore = ast.parse(caminho.read_text(encoding="utf-8", errors="ignore"))
        except SyntaxError:
            return set()
        nomes = set()
        for no in ast.walk(arvore):
            if isinstance(no, ast.Import):
                for a in no.names:
                    nomes.add(a.name.split(".")[0])
            elif isinstance(no, ast.ImportFrom) and no.level == 0 and no.module:
                nomes.add(no.module.split(".")[0])
        return nomes

    alcancados, fila = set(), [RAIZ / e for e in ENTRADAS if (RAIZ / e).exists()]
    while fila:
        atual = fila.pop()
        if atual.stem in alcancados:
            continue
        alcancados.add(atual.stem)
        for nome in imports_de(atual):
            alvo = locais.get(nome)
            if alvo:
                fila.append(alvo)
    return alcancados


def config_do_banco():
    cfg = RAIZ / "config.py"
    if not cfg.exists():
        return None
    for linha in cfg.read_text(encoding="utf-8", errors="ignore").splitlines():
        if re.search(r"CAMINHO.*BANCO|BANCO.*=|DB_PATH|DATABASE", linha, re.I):
            if "=" in linha and not linha.strip().startswith("#"):
                return linha.strip()
    return "(nao identifiquei a linha do banco em config.py)"


def coletar(alcancados):
    alvos = []
    for p in sorted(RAIZ.glob("*.py")):
        if not p.is_file() or p.stem in alcancados:
            continue
        if p.name in PROTEGIDOS:
            continue
        if p.name.startswith(PREFIXOS) or p.name in SOLTOS:
            alvos.append(p)
    for p in sorted(RAIZ.iterdir()):
        if p.is_file() and PADRAO_BAK.search(p.name):
            alvos.append(p)
    for nome in sorted(OUTROS):
        p = RAIZ / nome
        if p.is_file():
            alvos.append(p)
    return alvos


def kb(n):
    return f"{n / 1024:8.1f} KB"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--executar", action="store_true")
    args = ap.parse_args()

    alcancados = arvore_de_imports()
    alvos = coletar(alcancados)
    total = sum(p.stat().st_size for p in alvos)

    print(f"{'SIMULACAO' if not args.executar else 'EXECUCAO'}")
    print(f"Alcancados pelo app (preservados): {len(alcancados)}")
    print(f"Arquivos a mover: {len(alvos)}  |  {total / 1024:.1f} KB\n")

    for p in alvos:
        print(f"  {kb(p.stat().st_size)}  {p.name}")

    print("\n--- Banco configurado ---")
    linha = config_do_banco()
    print(f"  {linha}" if linha else "  config.py nao encontrado")

    raiz_db = RAIZ / "reembolsos.db"
    if raiz_db.exists():
        t = raiz_db.stat().st_size
        print(f"  reembolsos.db na raiz: {t} bytes", end="")
        print("  <-- VAZIO: conferir se e este que o app usa" if t == 0 else "")

    if not args.executar:
        print("\nSimulacao. Para mover:")
        print("  python limpar_raiz.py --executar")
        return

    destino = LIXEIRA / datetime.now().strftime("%Y%m%d_%H%M%S")
    destino.mkdir(parents=True, exist_ok=True)
    movidos = 0
    for p in alvos:
        try:
            shutil.move(str(p), str(destino / p.name))
            movidos += 1
        except OSError as e:
            print(f"  FALHOU: {p.name} -> {e}")
    print(f"\n{movidos} arquivos movidos para {destino}")
    print("Abra o app. Se tudo funcionar, esvazie _lixeira pelo Explorer.")


if __name__ == "__main__":
    main()
