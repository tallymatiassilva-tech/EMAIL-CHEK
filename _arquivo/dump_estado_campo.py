import inspect
import pdf_reader as pr

f = getattr(pr, "_estado_do_campo", None)
print("### _estado_do_campo (linha %d)" % f.__code__.co_firstlineno)
print(inspect.getsource(f))
