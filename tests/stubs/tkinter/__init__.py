class _Any:
    def __init__(self,*a,**k): pass
    def __getattr__(self,n): return _Any()
    def __call__(self,*a,**k): return _Any()
class Tk(_Any): pass
class Frame(_Any): pass
class Toplevel(_Any): pass
class Canvas(_Any): pass
class Label(_Any): pass
class StringVar(_Any): pass
class BooleanVar(_Any): pass
class IntVar(_Any): pass
def __getattr__(n): return _Any()
