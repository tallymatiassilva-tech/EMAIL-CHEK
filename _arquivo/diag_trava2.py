import time
ALVO = "talita.silva@jadlog.com.br/Caixa de Entrada/REEMBOLSO"

def medir(rotulo, fn):
    t0 = time.time()
    try:
        r = fn()
        print("  %-44s %6.2fs" % (rotulo, time.time() - t0))
        return r
    except Exception as e:
        print("  %-44s ERRO: %s" % (rotulo, e))
        return None

import outlook_reader as oc
import database as db

emails = medir("1. listar_emails_reembolso (pasta certa)",
               lambda: oc.listar_emails_reembolso(ALVO))
print("     ->", len(emails or []), "e-mails")

if emails:
    amostra = emails[:100]
    medir("2. Attachments.Count em 100 e-mails",
          lambda: [e["item"].Attachments.Count for e in amostra])
    medir("3. email_ja_processado em 100",
          lambda: [db.email_ja_processado(e.get("entry_id", "")) for e in amostra])
    medir("4. as mesmas 100 repetido (prova que nao ha cache)",
          lambda: [(e["item"].Attachments.Count,
                    db.email_ja_processado(e.get("entry_id", ""))) for e in amostra])
