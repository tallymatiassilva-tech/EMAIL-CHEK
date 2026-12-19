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
    if "reembolsos" in s and ("UPDATE" in s or "INSERT" in s):
        print("=" * 25, nome)
        print(s)
