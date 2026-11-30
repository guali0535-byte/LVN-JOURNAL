import os
import sys
import importlib.util

# Cargar la app Flask desde trading_journal/app.py sin colision de nombres
_app_path = os.path.join(os.path.dirname(__file__), '..', 'trading_journal', 'app.py')
_spec = importlib.util.spec_from_file_location("gexjournal_app", _app_path)
_mod = importlib.util.module_from_spec(_spec)
sys.modules["gexjournal_app"] = _mod
_spec.loader.exec_module(_mod)

app = _mod.app  # instancia Flask expuesta a Vercel