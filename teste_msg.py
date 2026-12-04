import outlook_reader as o
import win32com.client as wc

def boom(*a, **k):
    raise RuntimeError("(-2147023174, 'O servidor RPC nao esta disponivel.')")

for mod in (o, wc):
    for n in ("Dispatch", "DispatchEx", "GetActiveObject"):
        if hasattr(mod, n):
            setattr(mod, n, boom)

try:
    o.listar_pastas()
except o.OutlookIndisponivel as e:
    print("TELA:", e)
