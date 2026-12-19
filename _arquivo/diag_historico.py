import inspect
import persistence

for nome in sorted(dir(persistence)):
    obj = getattr(persistence, nome)
    if not inspect.isfunction(obj) or obj.__module__ != persistence.__name__:
        continue
    try:
        s = inspect.getsource(obj)
    except OSError:
        continue
    if "historico" in s or "status_anterior" in s:
        print("=" * 30, nome)
        print(s)
        print()
