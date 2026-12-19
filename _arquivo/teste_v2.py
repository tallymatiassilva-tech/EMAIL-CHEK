import outlook_reader as o
import win32com.client as wc

print("tipos:", [t.__name__ for t in o._ERROS_COM] or "VAZIO")
print("protegidas:", len(o._protegidas), "| puladas:", o._puladas)

try:
    wc.GetActiveObject("NaoExiste.ProgID.Inexistente")
    erro = None
except Exception as e:
    erro = e

print("erro real:", type(erro).__name__, "| isinstance:", isinstance(erro, o._ERROS_COM))

try:
    o._guardrail_outlook(lambda: (_ for _ in ()).throw(erro))()
except o.OutlookIndisponivel as e:
    print("COM        ->", e)

try:
    o._guardrail_outlook(lambda: (_ for _ in ()).throw(ValueError("pasta sem permissao")))()
except ValueError as e:
    print("ValueError -> passa direto:", e)
except o.OutlookIndisponivel:
    print("ERRADO: ValueError mascarado")
