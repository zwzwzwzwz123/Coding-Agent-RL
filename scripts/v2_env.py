"""Reuse locked v1 wheels. Never modify a previously published environment."""
import sys
from v2_local import activate,OUT,V1,read,write_once
activate()
import pool_env
from types import FunctionType

# Distribution locks keep literal dots. Wheel filenames still use PEP 503 normalization.
def env_key(value):
    return value.lower().replace("_","-")

def build():
    scope=dict(vars(pool_env),canonicalize_name=env_key)
    FunctionType(pool_env.main.__code__,scope)()

if __name__=="__main__":
    if "--parent" in sys.argv:
        parent=sys.argv[sys.argv.index("--parent")+1]
        path=V1.parent/"env"/(parent+".json")
        if path.exists():
            write_once(OUT/"env"/path.name,read(path))
    build()
