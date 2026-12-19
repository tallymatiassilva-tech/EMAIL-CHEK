import outlook_reader as o
print("tipos COM:", o._ERROS_COM or "VAZIO - guardrail desativado na pratica")

erro_com = o._ERROS_COM[0](-2147023174, "O servidor RPC nao esta disponivel.", None, None)
try:
    o._guardrail_outlook(lambda: (_ for _ in ()).throw(erro_com))()
except o.OutlookIndisponivel as e:
    print("COM        ->", e)

try:
    o._guardrail_outlook(lambda: (_ for _ in ()).throw(ValueError("pasta sem permissao")))()
except o.OutlookIndisponivel:
    print("ERRADO: ValueError foi mascarado")
except ValueError as e:
    print("ValueError -> passa direto:", e)
