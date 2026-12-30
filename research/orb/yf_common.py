import sys; sys.argv=[sys.argv[0],*sys.argv[1:]]
import importlib, pathlib
_a=sys.argv; sys.argv=['load']; import load; sys.argv=_a
HERE=load.HERE; ALL=[s.split('.')[0] for s in load.nas+load.ny]; U='https://query1.finance.yahoo.com/v8/finance/chart/'
