import time

def medir(rotulo, fn):
    t0 = time.time()
    try:
        r = fn()
        print("  %-46s %6.2fs" % (rotulo, time.time() - t0))
        return r
    except Exception as e:
        print("  %-46s ERRO: %s" % (rotulo, e))
        return None

print("Se nao terminar em 60s, Ctrl+C: a etapa sem linha e a culpada.\n")

import outlook_reader as oc
import database as db

pastas = medir("1. listar_pastas()", lambda: oc.listar_pastas())
print("     ->", len(pastas or []), "pastas")

alvo = None
for p in (pastas or []):
    if "REEMBOLSO" in (p.get("nome") or "").upper():
        alvo = p
        break

if alvo:
    print("     alvo:", alvo.get("caminho"))
    emails = medir("2. listar_emails_reembolso()",
                   lambda: oc.listar_emails_reembolso(alvo["caminho"]))
    print("     ->", len(emails or []), "e-mails")
    if emails:
        amostra = emails[:100]
        medir("3. Attachments.Count em 100 e-mails",
              lambda: [e["item"].Attachments.Count for e in amostra])
        medir("4. email_ja_processado em 100",
              lambda: [db.email_ja_processado(e.get("entry_id", "")) for e in amostra])
