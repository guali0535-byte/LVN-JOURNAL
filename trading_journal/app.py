"""
GexJournal — Trading Journal Web Application
Flask + SQLite. Sincronización con Rithmic/Lucid (pendiente).
"""

import os
import re
import csv
import io
import json
from datetime import datetime, timedelta
from pathlib import Path

from flask import Flask, render_template, jsonify, request
from sqlalchemy import create_engine, Column, Integer, String, Float, DateTime, Text, Numeric
from sqlalchemy.orm import sessionmaker, declarative_base

# ------------------------------------------------------------------
# Rutas y base de datos (ancladas a la raiz del proyecto, no al cwd)
# ------------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent          # trading_journal/
ROOT_DIR = BASE_DIR.parent                          # GexJournal/
DB_PATH = ROOT_DIR / 'trading_journal.db'

app = Flask(
    __name__,
    template_folder=str(BASE_DIR / 'templates'),
    static_folder=str(BASE_DIR / 'static'),
)
app.config['SECRET_KEY'] = 'trading-journal-secret-key'

UPLOAD_DIR = BASE_DIR / 'static' / 'uploads'
try:
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
except OSError:
    pass  # FS read-only (ej. Vercel): la carpeta ya existe en el bundle o no se puede crear

# ------------------------------------------------------------------
# Base de datos: Postgres (Vercel/produccion) si DATABASE_URL esta
# definida; si no, SQLite local para desarrollo.
# ------------------------------------------------------------------
DATABASE_URL = os.environ.get('DATABASE_URL')
if DATABASE_URL:
    # Supabase/Neon entregan "postgres://" o "postgresql://" sin driver.
    # Usamos psycopg2 (psycopg2-binary) que es el driver instalado.
    if DATABASE_URL.startswith('postgres://'):
        DATABASE_URL = DATABASE_URL.replace('postgres://', 'postgresql+psycopg2://', 1)
    elif DATABASE_URL.startswith('postgresql://'):
        DATABASE_URL = DATABASE_URL.replace('postgresql://', 'postgresql+psycopg2://', 1)
    engine = create_engine(DATABASE_URL, future=True, pool_pre_ping=True)
else:
    engine = create_engine(f'sqlite:///{DB_PATH}', future=True)

Base = declarative_base()
Session = sessionmaker(bind=engine, future=True)


class Account(Base):
    """Cuenta de trading (DT Terminal: live / prop / forward-test / paper)."""
    __tablename__ = 'accounts'

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(120), nullable=False)
    category = Column(String(20), default='paper')   # live / prop / forward_test / paper
    firm_broker = Column(String(120))                # Lucid, Tradovate, ...
    external_id = Column(String(80))                 # id de cuenta en el proveedor
    environment = Column(String(10), default='demo') # demo / live
    status = Column(String(30))                      # activa / funded / evaluando ...
    balance = Column(Numeric(12, 2))
    initial_balance = Column(Numeric(12, 2))
    notes = Column(String(500))
    is_synced = Column(Integer, default=0)           # 1: creada por conexiÃ³n Tradovate
    created_at = Column(DateTime, default=datetime.utcnow)


class Payout(Base):
    """Pago/payout de una cuenta (seccion Payouts de DT)."""
    __tablename__ = 'payouts'

    id = Column(Integer, primary_key=True, autoincrement=True)
    account_id = Column(Integer, nullable=False)
    amount = Column(Numeric(10, 2), nullable=False)
    paid_at = Column(String(20), nullable=False)      # formato YYYY-MM-DD
    status = Column(String(20), default='pagado')     # pagado / pendiente
    notes = Column(String(300))
    created_at = Column(DateTime, default=datetime.utcnow)


class OrderEntry(Base):
    """Orden cruda de un proveedor (seccion Orders de DT)."""
    __tablename__ = 'orders'

    id = Column(Integer, primary_key=True, autoincrement=True)
    external_id = Column(String(80))                 # id de la orden en Tradovate
    connection_id = Column(Integer)                  # broker_connection.id
    account_external_id = Column(String(80))         # cuenta del proveedor
    account_name = Column(String(120))
    symbol = Column(String(30), nullable=False)
    side = Column(String(10), nullable=False)        # BUY / SELL
    qty = Column(Integer, default=0)
    price = Column(Numeric(10, 4))
    order_type = Column(String(20))                  # Limit / Market / Stop
    status = Column(String(30))                      # Filled / Working / Cancelled
    filled_qty = Column(Integer)
    time_placed = Column(DateTime)
    time_filled = Column(DateTime)
    commission = Column(Float)
    source = Column(String(20), default='tradovate')
    screenshot_url = Column(String(500))
    screenshots = Column(Text)                       # JSON: lista de capturas
    created_at = Column(DateTime, default=datetime.utcnow)


class JournalEntry(Base):
    """Entrada/libreta diaria (seccion Entries de DT: nota del dia)."""
    __tablename__ = 'journal_entries'

    id = Column(Integer, primary_key=True, autoincrement=True)
    date = Column(DateTime, nullable=False, default=datetime.utcnow)
    title = Column(String(200))
    body = Column(Text)
    mood = Column(String(20))                        # bien / normal / mal
    tags = Column(String(200))
    screenshot_url = Column(String(500))
    screenshots = Column(Text)                       # JSON: lista de capturas
    created_at = Column(DateTime, default=datetime.utcnow)


class Playbook(Base):
    """Playbook: setup con sus reglas (seccion Playbook de DT)."""
    __tablename__ = 'playbooks'

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(120), nullable=False)
    description = Column(Text)
    market = Column(String(80))                      # MNQ, NQ, ES ...
    session = Column(String(30))                     # NY / Londres / Asia
    entry_rules = Column(Text)
    exit_rules = Column(Text)
    management_rules = Column(Text)
    status = Column(String(20), default='pruebas')   # pruebas / activo / retirado
    color = Column(String(20))
    screenshot_url = Column(String(500))
    screenshots = Column(Text)                       # JSON: lista de capturas
    created_at = Column(DateTime, default=datetime.utcnow)


class PremarketPlan(Base):
    """Plan premarket diario: escenarios esperados (E1, E2...) + niveles clave.

    scenarios JSON: [{title, dir, entry, si, entonces}, ...]
    levels    JSON: [{label, kind, price, note}, ...]"""
    __tablename__ = 'premarket_plans'

    id = Column(Integer, primary_key=True, autoincrement=True)
    date = Column(DateTime, nullable=False)
    symbol = Column(String(20))                      # NQ / MNQ / ES ...
    preferred = Column(String(80))                   # "Prefiero escenario alcista"
    contexto = Column(Text)                          # contexto gamma + mi lectura
    active_idx = Column(Integer)                     # escenario en curso (clic en el widget)
    watch = Column(Text)                             # nota "Watch" del pie
    screenshots = Column(Text)                       # JSON: lista de capturas del grafico
    scenarios = Column(Text)                         # JSON
    levels = Column(Text)                            # JSON
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow)


class BrokerConnection(Base):
    """Conexion a un proveedor (DT: integrations). GexJournal: Tradovate/Lucid."""
    __tablename__ = 'broker_connections'

    id = Column(Integer, primary_key=True, autoincrement=True)
    provider = Column(String(20), default='tradovate')
    firm_name = Column(String(120), default='Lucid Trading')
    environment = Column(String(10), default='demo')  # demo / live
    username_b64 = Column(String(300))                # login (obfuscado, uso local)
    password_b64 = Column(String(300))
    api_cid_b64 = Column(String(100))                 # API key id de Tradovate (opcional)
    api_sec_b64 = Column(String(300))                 # API key secret (opcional)
    account_ids = Column(String(300))                 # ids externos elegidos, CSV "1,2"
    account_names = Column(String(500))               # nombres, CSV
    status = Column(String(30), default='connected')  # connected / error
    last_error = Column(String(300))
    last_sync_at = Column(DateTime)
    created_at = Column(DateTime, default=datetime.utcnow)


class AppSetting(Base):
    """Listas de opciones editables por el usuario (tipo Notion): confluencias, etc."""
    __tablename__ = 'app_settings'

    id = Column(Integer, primary_key=True, autoincrement=True)
    key = Column(String(60), nullable=False, unique=True)
    value = Column(Text)                              # JSON: [{name, color}, ...]
    updated_at = Column(DateTime, default=datetime.utcnow)


class CustomList(Base):
    """Listas de opciones nuevas creadas por el usuario desde la web.

    Cada lista se guarda como AppSetting con la misma key y aparece como
    campo extra (select) en el modal de registrar trade."""
    __tablename__ = 'custom_lists'

    key = Column(String(40), primary_key=True)        # slug: empcion, broker...
    label = Column(String(60), nullable=False)        # nombre visible
    colored = Column(Integer, default=0)
    position = Column(Integer, default=0)
    created_at = Column(DateTime, default=datetime.utcnow)


class Trade(Base):
    """Modelo de operacion de trading"""
    __tablename__ = 'trades'

    id = Column(Integer, primary_key=True, autoincrement=True)
    date = Column(DateTime, nullable=False)
    pair = Column(String(50), nullable=False)
    type_ = Column(String(20), nullable=False)              # LONG / SHORT
    result = Column(String(30))                             # WIN / LOSS / WIN PARCIAL / BE
    session = Column(String(30))                            # ASIA / LONDRES / NEW YORK / OTRA
    setup = Column(String(50))
    rr = Column(Float)
    entry_price = Column(Numeric(10, 4))
    exit_price = Column(Numeric(10, 4))
    volume = Column(Integer)
    stop_loss = Column(Numeric(10, 4))
    take_profit = Column(Numeric(10, 4))
    pnl = Column(Numeric(10, 2), nullable=False)
    commission = Column(Float)
    slippage = Column(Float)
    reason = Column(Text)
    notes = Column(Text)
    screenshot_url = Column(String(500))
    screenshots = Column(Text)                       # JSON: lista de capturas
    custom_fields = Column(Text)                     # JSON: {key: valor} de listas propias
    # --- estilo DT Terminal: campos ampliados ---
    account = Column(String(80))                     # cuenta con la que opero
    tags = Column(String(200))
    confidence = Column(Integer)                     # nivel de confianza 1-10
    confluences = Column(Text)                       # JSON: ["FVG", "OB", ...]
    is_missed = Column(Integer, default=0)           # 1 = setup perdido (no trade)
    kept_out = Column(String(30))                    # por que no entre (missed)
    created_at = Column(DateTime, default=datetime.utcnow)

    def __repr__(self):
        return f"<Trade {self.id}: {self.pair} {self.type_} P&L: ${self.pnl}>"


try:
    Base.metadata.create_all(engine)
except Exception:
    pass  # En entornos read-only (ej. Vercel) la BD ya existe y no se puede escribir


def _ensure_columns():
    """Migracion minima: anade columnas nuevas a tablas viejas de SQLite."""
    targets = {
        'broker_connections': [('api_cid_b64', 'api_cid_b64 VARCHAR(100)'),
                               ('api_sec_b64', 'api_sec_b64 VARCHAR(300)')],
        'orders': [('screenshot_url', 'screenshot_url VARCHAR(500)'),
                   ('screenshots', 'screenshots TEXT')],
        'playbooks': [('screenshot_url', 'screenshot_url VARCHAR(500)'),
                      ('screenshots', 'screenshots TEXT')],
        'journal_entries': [('screenshots', 'screenshots TEXT')],
        'trades': [('screenshot_url', 'screenshot_url VARCHAR(500)'),
                   ('screenshots', 'screenshots TEXT'),
                   ('custom_fields', 'custom_fields TEXT'),
                   ('account', 'account VARCHAR(80)'),
                   ('tags', 'tags VARCHAR(200)'),
                   ('confidence', 'confidence INTEGER'),
                   ('confluences', 'confluences TEXT'),
                   ('is_missed', 'is_missed INTEGER DEFAULT 0'),
                   ('kept_out', 'kept_out VARCHAR(30)')],
        'premarket_plans': [('contexto', 'contexto TEXT'),
                            ('screenshots', 'screenshots TEXT')],
    }
    with engine.begin() as cx:
        for table, cols in targets.items():
            names = [r[1] for r in cx.exec_driver_sql(f'PRAGMA table_info({table})')]
            if not names:
                continue
            for col, ddl in cols:
                if col not in names:
                    cx.exec_driver_sql(f'ALTER TABLE {table} ADD COLUMN {ddl}')


if not os.environ.get('DATABASE_URL'):
    _ensure_columns()


# ------------------------------------------------------------------
# Utilidades
# ------------------------------------------------------------------
ES_MONTHS = {
    'enero': 1, 'febrero': 2, 'marzo': 3, 'abril': 4, 'mayo': 5, 'junio': 6,
    'julio': 7, 'agosto': 8, 'septiembre': 9, 'setiembre': 9, 'octubre': 10,
    'noviembre': 11, 'diciembre': 12,
}


def parse_es_date(value):
    """Parsea fechas del journal: '17 de agosto de 2026' o ISO 'YYYY-MM-DD'."""
    if value is None:
        return None
    s = str(value).strip().lower()
    m = re.match(r'^(\d{1,2}) de ([a-z]+) de (\d{4})', s)
    if m:
        day, month_name, year = int(m.group(1)), m.group(2), int(m.group(3))
        month = ES_MONTHS.get(month_name)
        if month:
            return datetime(year, month, day)
    for fmt in ('%Y-%m-%d', '%d/%m/%Y', '%Y-%m-%d %H:%M:%S'):
        try:
            return datetime.strptime(s[: len(fmt) + 10], fmt).replace(
                hour=0, minute=0, second=0
            ) if fmt != '%Y-%m-%d %H:%M:%S' else datetime.strptime(s, fmt)
        except ValueError:
            continue
    return None


def parse_time(value):
    """Parsea '21:00' o '9:38' a (h, m)."""
    if not value:
        return (0, 0)
    m = re.match(r'^(\d{1,2}):(\d{2})', str(value).strip())
    if m:
        return (int(m.group(1)), int(m.group(2)))
    return (0, 0)


def clean_result(value):
    """'WIN??' -> 'WIN'."""
    if not value:
        return None
    return str(value).replace('?', '').strip()


def parse_number(value, default=None):
    if value in (None, '', '??', '-'):
        return default
    try:
        return float(str(value).replace(',', '.'))
    except (TypeError, ValueError):
        return default


def trade_to_dict(t):
    def num(v):
        return float(v) if v is not None else None

    import json as _json
    try:
        conflu = _json.loads(t.confluences) if t.confluences else []
    except Exception:
        conflu = []

    return {
        'id': t.id,
        'date': t.date.strftime('%Y-%m-%d') if t.date else None,
        'time': t.date.strftime('%H:%M') if t.date else None,
        'pair': t.pair,
        'type_': t.type_,
        'result': t.result or ('WIN' if (t.pnl or 0) > 0 else 'LOSS'),
        'session': t.session,
        'setup': t.setup,
        'rr': t.rr,
        'entry_price': num(t.entry_price),
        'exit_price': num(t.exit_price),
        'volume': t.volume,
        'stop_loss': num(t.stop_loss),
        'take_profit': num(t.take_profit),
        'pnl': num(t.pnl),
        'reason': t.reason,
        'notes': t.notes,
        'account': t.account,
        'tags': t.tags,
        'confidence': t.confidence,
        'confluences': conflu,
        'is_missed': bool(t.is_missed),
        'kept_out': t.kept_out,
        'screenshot_url': t.screenshot_url,
        'screenshots': _screenshots_list(t.screenshots, t.screenshot_url),
        'custom': _custom_fields(t.custom_fields),
    }


def _num(column_values):
    return float(column_values) if column_values is not None else None


def _custom_fields(raw):
    """JSON dict {key: valor} de las listas propias del usuario."""
    try:
        d = json.loads(raw) if raw else {}
    except Exception:
        d = {}
    return d if isinstance(d, dict) else {}


def _store_custom(data):
    """Dict de campos personalizados desde el payload (o None si no viene)."""
    if 'custom' not in data:
        return None
    c = data.get('custom')
    if not isinstance(c, dict):
        c = {}
    clean = {}
    for k, v in c.items():
        k = str(k).strip()[:40]
        v = str(v or '').strip()[:120]
        if k and v:
            clean[k] = v
    return json.dumps(clean, ensure_ascii=False) if clean else None


def _screenshots_list(raw, legacy=None):
    """JSON de lista de capturas; incorpora la screenshot_url antigua."""
    try:
        lst = json.loads(raw) if raw else []
    except Exception:
        lst = []
    if not isinstance(lst, list):
        lst = []
    lst = [u for u in lst if isinstance(u, str) and u]
    if legacy and legacy not in lst:
        lst.insert(0, legacy)
    return lst


def _store_screenshots(data):
    """Lista de URLs de capturas desde el payload (o None si no viene)."""
    if 'screenshots' not in data:
        return None
    lst = data.get('screenshots')
    if not isinstance(lst, list):
        lst = []
    return json.dumps([u for u in lst if isinstance(u, str) and u][:12])


# ------------------------------------------------------------------
# Importacion unificada: journal CSV / Rithmic Order History CSV
# ------------------------------------------------------------------
def detect_csv_format(text):
    """'journal' | 'rithmic' | None."""
    head = text[:8192].lower()
    if 'instrumento' in head:
        return 'journal'
    if 'symbol' in head and ('qty filled' in head or 'avg fill price' in head
                             or 'order number' in head or 'buy/sell' in head):
        return 'rithmic'
    return None


def _import_rithmic_text(text, filename='rithmic'):
    """CSV de Order History de R|Trader -> empareja fills y guarda trades."""
    from rithmic_import import parse_rithmic_csv

    parsed = parse_rithmic_csv(text)
    session = Session()
    existing = {
        (t.date.strftime('%Y-%m-%d %H:%M:%S'), t.pair, float(t.pnl or 0))
        for t in session.query(Trade).all()
    }
    imported = skipped = failed = 0
    for t in parsed:
        try:
            raw_time = t.get('exit_time') or t.get('entry_time')
            if raw_time:
                dt = datetime.strptime(raw_time, '%Y-%m-%d %H:%M:%S')
            else:
                dt = datetime.strptime(t['date'], '%Y-%m-%d')
            key = (dt.strftime('%Y-%m-%d %H:%M:%S'), t['pair'], t['pnl'])
            if key in existing:
                skipped += 1
                continue
            existing.add(key)
            pnl = t['pnl']
            session.add(Trade(
                date=dt,
                pair=t['pair'].upper(),
                type_=(t['type_'] or 'LONG').upper(),
                result='WIN' if pnl > 0 else ('LOSS' if pnl < 0 else 'BE'),
                session='OTRA',
                setup='RITHMIC',
                pnl=pnl,
                entry_price=t.get('entry_price'),
                exit_price=t.get('exit_price'),
                volume=t.get('volume'),
                notes=f"Auto-import Rithmic · fill in={t.get('entry_time')} out={t.get('exit_time')}",
            ))
            imported += 1
        except Exception:
            failed += 1
    session.commit()
    session.close()
    return {'imported': imported, 'skipped': skipped, 'failed': failed,
            'file': filename, 'source': 'rithmic'}


# ------------------------------------------------------------------
# Parser del CSV del journal (formato Notion export)
# ------------------------------------------------------------------
JOURNAL_COLUMNS = {
    'Date': 'date',
    'Instrumento': 'pair',
    'Direction': 'type_',
    'Session': 'session',
    'Setup': 'setup',
    'RR': 'rr',
    'Time': 'time',
    'PnL$': 'pnl',
    'Result': 'result',
    'Why': 'reason',
    'Improve': 'notes',
}


def import_any_csv(text, filename='upload'):
    """Importa un CSV detectando automaticamente el formato."""
    fmt = detect_csv_format(text)
    if fmt == 'journal':
        return import_journal_text(text, filename)
    if fmt == 'rithmic':
        return _import_rithmic_text(text, filename)
    print(f'    ~ {filename}: formato no reconocido, omitido')
    return {'imported': 0, 'skipped': 0, 'failed': 0, 'file': filename}


def import_journal_csv(file_stream, filename='upload'):
    """Importa un CSV desde un stream (compatibilidad con llamadas previas)."""
    text = file_stream.read().decode('utf-8-sig', errors='replace')
    return import_any_csv(text, filename)


def import_journal_text(text, filename='upload'):
    """Importa un CSV con formato del journal. Devuelve conteos."""
    sample = text[:4096]
    dialect = 'excel'
    try:
        dialect = csv.Sniffer().sniff(sample)
    except csv.Error:
        pass

    reader = csv.DictReader(io.StringIO(text), dialect=dialect)
    fields = {f.strip(): f for f in (reader.fieldnames or [])}

    # Detectar columnas (insensible a espacios finales)
    def col(name):
        for key in (name, name + '$'):
            if key in fields:
                return fields[key]
        return None

    c_date, c_pair, c_dir, c_sess = col('Date'), col('Instrumento'), col('Direction'), col('Session')
    c_setup, c_rr, c_time, c_pnl = col('Setup'), col('RR'), col('Time'), col('PnL')
    c_result, c_why, c_improve = col('Result'), col('Why'), col('Improve')

    if not (c_pnl and c_date):
        # CSV de otro formato (p. ej. export parcial): no importa nada
        return {'imported': 0, 'skipped': 0, 'failed': 0, 'file': filename}

    session_db = Session()
    imported, skipped, failed = 0, 0, 0

    # Duplicados: (fecha, par, hora, pnl)
    existing = {
        (t.date.strftime('%Y-%m-%d'), t.pair, t.date.strftime('%H:%M'), float(t.pnl or 0))
        for t in session_db.query(Trade).all()
    }

    for row in reader:
        try:
            pnl = parse_number(row.get(c_pnl) if c_pnl else None)
            if pnl is None:
                skipped += 1
                continue

            day = parse_es_date(row.get(c_date) if c_date else None)
            if day is None:
                day = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
            hour, minute = parse_time(row.get(c_time) if c_time else None)
            dt = day.replace(hour=hour, minute=minute)

            pair = (row.get(c_pair) if c_pair else 'N/A').strip() or 'N/A'
            type_ = (row.get(c_dir) if c_dir else '').strip().upper() or (
                'LONG' if pnl > 0 else 'SHORT'
            )
            time_str = f'{hour:02d}:{minute:02d}'

            key = (dt.strftime('%Y-%m-%d'), pair, time_str, pnl)
            if key in existing:
                skipped += 1
                continue
            existing.add(key)

            result = clean_result(row.get(c_result) if c_result else None) or (
                'WIN' if pnl > 0 else 'LOSS'
            )
            session_val = (row.get(c_sess) if c_sess else '').strip() or 'OTRA'
            setup_val = (row.get(c_setup) if c_setup else '').strip() or '—'
            rr_raw = str(row.get(c_rr) if c_rr else '').replace('+', '').strip()
            rr = parse_number(rr_raw)

            session_db.add(Trade(
                date=dt,
                pair=pair,
                type_=type_,
                result=result,
                session=session_val,
                setup=setup_val,
                rr=rr,
                pnl=pnl,
                reason=row.get(c_why) if c_why else None,
                notes=row.get(c_improve) if c_improve else None,
            ))
            imported += 1
        except Exception:
            failed += 1

    session_db.commit()
    session_db.close()
    return {'imported': imported, 'skipped': skipped, 'failed': failed, 'file': filename}


# ------------------------------------------------------------------
# Integracion futura: Rithmic API
# ------------------------------------------------------------------
RITHMIC_API_KEY = os.getenv('RITHMIC_API_KEY', '')
RITHMIC_API_URL = 'https://api.rithmic.com'


# ------------------------------------------------------------------
# Rutas de la aplicacion
# ------------------------------------------------------------------
@app.route('/')
def index():
    return render_template('index.html')


# ==================================================================
# Listas de opciones editables (tipo Notion): confluencias, keep_out,
# estrategias, sesiones, pares... 100% gestionadas desde la web,
# sin plantillas base: la lista arranca vacia y el usuario la llena.
#   GET  /api/options            -> {confluencias: [...], ...}
#   PUT  /api/options/<key>      -> guarda la lista completa
# ==================================================================
def _options_dict(session):
    out = {}
    for s in session.query(AppSetting).all():
        try:
            out[s.key] = json.loads(s.value or '[]')
        except Exception:
            out[s.key] = []
    return out


@app.route('/api/options')
def get_options():
    session = Session()
    opts = _options_dict(session)
    session.close()
    return jsonify(opts)


@app.route('/api/options/<key>', methods=['PUT'])
def put_options(key):
    data = request.json or {}
    if not isinstance(data.get('options'), list):
        return jsonify({'success': False, 'error': 'Se esperaba una lista'}), 400
    clean = [{'name': str(o.get('name', ''))[:60], 'color': str(o.get('color', 'dim'))[:20]}
             for o in data['options'] if str(o.get('name', '')).strip()]
    session = Session()
    s = session.query(AppSetting).filter(AppSetting.key == key).first()
    if s is None:
        s = AppSetting(key=key)
        session.add(s)
    s.value = json.dumps(clean, ensure_ascii=False)
    session.commit()
    session.close()
    return jsonify({'success': True})


# ==================================================================
# Listas de opciones nuevas creadas por el usuario (campos extra del
# modal de registrar trade). Los valores viven en app_settings con la
# misma key, asi /api/options las sirve sin cambios.
# ==================================================================
BUILTIN_LIST_KEYS = {'confluencias', 'kept_out', 'setups', 'sesiones', 'pares'}


def _slugify(text):
    s = text.strip().lower()
    s = ''.join(c for c in s if ord(c) < 128)
    s = re.sub(r'[^a-z0-9]+', '_', s).strip('_')
    return s[:36] or 'lista'


def _custom_list_dict(c):
    return {'key': c.key, 'label': c.label, 'colored': bool(c.colored),
            'position': c.position}


@app.route('/api/custom-lists')
def get_custom_lists():
    session = Session()
    rows = session.query(CustomList).order_by(CustomList.position,
                                              CustomList.created_at).all()
    out = [_custom_list_dict(c) for c in rows]
    session.close()
    return jsonify(out)


@app.route('/api/custom-lists', methods=['POST'])
def add_custom_list():
    data = request.json or {}
    label = (data.get('label') or '').strip()[:60]
    if not label:
        return jsonify({'success': False, 'error': 'Falta el nombre de la lista'}), 400
    session = Session()
    taken = set(BUILTIN_LIST_KEYS)
    taken |= {c.key for c in session.query(CustomList.key).all()}
    taken |= {k for (k,) in session.query(AppSetting.key).all()}
    base = _slugify(label)
    slug, n = base, 2
    while slug in taken:
        slug = f'{base}_{n}'
        n += 1
    cl = CustomList(key=slug, label=label,
                    colored=1 if data.get('colored') else 0,
                    position=int(data.get('position') or 0))
    session.add(cl)
    if not session.query(AppSetting).filter(AppSetting.key == slug).first():
        session.add(AppSetting(key=slug, value='[]'))
    session.commit()
    out = _custom_list_dict(cl)
    session.close()
    return jsonify({'success': True, 'list': out})


@app.route('/api/custom-lists/<key>', methods=['PUT'])
def rename_custom_list(key):
    data = request.json or {}
    label = (data.get('label') or '').strip()[:60]
    if not label:
        return jsonify({'success': False, 'error': 'Falta el nombre'}), 400
    session = Session()
    c = session.query(CustomList).filter(CustomList.key == key).first()
    if c is None:
        session.close()
        return jsonify({'success': False, 'error': 'Lista no encontrada'}), 404
    c.label = label
    session.commit()
    session.close()
    return jsonify({'success': True})


@app.route('/api/custom-lists/<key>', methods=['DELETE'])
def delete_custom_list(key):
    if key in BUILTIN_LIST_KEYS:
        return jsonify({'success': False, 'error': 'No se puede borrar una lista base'}), 400
    session = Session()
    c = session.query(CustomList).filter(CustomList.key == key).first()
    if c is None:
        session.close()
        return jsonify({'success': False, 'error': 'Lista no encontrada'}), 404
    session.delete(c)
    s = session.query(AppSetting).filter(AppSetting.key == key).first()
    if s is not None:
        session.delete(s)
    session.commit()
    session.close()
    return jsonify({'success': True})


@app.route('/api/trades')
def get_trades():
    session = Session()
    trades = session.query(Trade).order_by(Trade.date.asc()).all()
    payload = [trade_to_dict(t) for t in trades]
    session.close()
    return jsonify(payload)


@app.route('/api/trades/add', methods=['POST'])
def add_trade():
    data = request.json or {}
    try:
        day = parse_es_date(data.get('date')) or datetime.now()
    except Exception:
        day = datetime.now()
    hour, minute = parse_time(data.get('time'))
    pnl = float(data.get('pnl') or 0)
    is_missed = 1 if data.get('is_missed') else 0
    if is_missed:
        pnl = 0

    session = Session()
    trade = Trade(
        date=day.replace(hour=hour, minute=minute, second=0, microsecond=0),
        pair=(data.get('pair') or 'N/A').strip().upper() or 'N/A',
        type_=(data.get('type_') or 'LONG').strip().upper(),
        result='MISSED' if is_missed else (clean_result(data.get('result')) or
                                           ('WIN' if pnl > 0 else 'LOSS')),
        session=(data.get('session') or 'OTRA').strip().upper() or 'OTRA',
        setup=(data.get('setup') or '').strip() or '—',
        rr=parse_number(data.get('rr')),
        entry_price=parse_number(data.get('entry_price')),
        exit_price=parse_number(data.get('exit_price')),
        volume=int(data.get('volume')) if data.get('volume') not in (None, '', 0) else None,
        stop_loss=parse_number(data.get('stop_loss')),
        take_profit=parse_number(data.get('take_profit')),
        pnl=pnl,
        reason=data.get('reason'),
        notes=data.get('notes'),
        account=(data.get('account') or '').strip()[:80] or None,
        tags=(data.get('tags') or '').strip()[:200] or None,
        confidence=int(data.get('confidence')) if data.get('confidence') else None,
        confluences=json.dumps(data.get('confluences') or []),
        is_missed=is_missed,
        kept_out=(data.get('kept_out') or '').strip()[:30] or None,
        screenshot_url=data.get('screenshot_url'),
        screenshots=_store_screenshots(data),
        custom_fields=_store_custom(data),
    )
    session.add(trade)
    session.commit()
    tid = trade.id
    session.close()
    return jsonify({'success': True, 'id': tid})


@app.route('/api/trades/<int:trade_id>', methods=['DELETE', 'PUT'])
def edit_trade(trade_id):
    """Elimina un trade o actualiza sus campos (edicion desde la web)."""
    session = Session()
    trade = session.query(Trade).filter(Trade.id == trade_id).first()
    if trade is None:
        session.close()
        return jsonify({'success': False, 'error': 'Trade no encontrado'}), 404
    if request.method == 'DELETE':
        session.delete(trade)
        session.commit()
        session.close()
        return jsonify({'success': True})
    data = request.json or {}
    try:
        day = parse_es_date(data.get('date')) or trade.date
    except Exception:
        day = trade.date
    hour, minute = parse_time(data.get('time'))
    if data.get('time'):
        day = day.replace(hour=hour, minute=minute, second=0, microsecond=0)

    if 'pair' in data:
        trade.pair = (str(data['pair']) or 'N/A').strip().upper()[:50] or 'N/A'
    if 'type_' in data:
        trade.type_ = (str(data['type_']) or 'LONG').strip().upper()[:20] or 'LONG'
    if 'session' in data:
        trade.session = (str(data['session']) or 'OTRA').strip().upper()[:30] or 'OTRA'
    if 'setup' in data:
        trade.setup = (str(data['setup']) or '').strip()[:50] or '—'
    if 'rr' in data:
        trade.rr = parse_number(data.get('rr'))
    if 'entry_price' in data:
        trade.entry_price = parse_number(data.get('entry_price'))
    if 'exit_price' in data:
        trade.exit_price = parse_number(data.get('exit_price'))
    if 'stop_loss' in data:
        trade.stop_loss = parse_number(data.get('stop_loss'))
    if 'take_profit' in data:
        trade.take_profit = parse_number(data.get('take_profit'))
    if 'volume' in data:
        trade.volume = int(data['volume']) if data.get('volume') not in (None, '', 0) else None
    if 'pnl' in data:
        trade.pnl = float(data.get('pnl') or 0)
    if 'result' in data:
        trade.result = clean_result(data.get('result')) or \
            ('WIN' if (trade.pnl or 0) > 0 else 'LOSS')
    if 'reason' in data:
        trade.reason = data.get('reason')
    if 'notes' in data:
        trade.notes = data.get('notes')
    if 'account' in data:
        trade.account = (str(data.get('account') or '').strip()[:80]) or None
    if 'tags' in data:
        trade.tags = (str(data.get('tags') or '').strip()[:200]) or None
    if 'confidence' in data:
        trade.confidence = int(data['confidence']) if data.get('confidence') else None
    if 'confluences' in data:
        trade.confluences = json.dumps(data.get('confluences') or [])
    if 'kept_out' in data:
        trade.kept_out = (str(data.get('kept_out') or '').strip()[:30]) or None
    if 'is_missed' in data:
        is_missed = 1 if data.get('is_missed') else 0
        trade.is_missed = is_missed
        if is_missed:
            trade.pnl = 0
            trade.result = 'MISSED'
    if 'screenshot_url' in data:
        trade.screenshot_url = data.get('screenshot_url')
    shots = _store_screenshots(data)
    if shots is not None:
        trade.screenshots = shots
    cf = _store_custom(data)
    if cf is not None:
        trade.custom_fields = cf
    session.commit()
    session.close()
    return jsonify({'success': True})


@app.route('/api/trades/import-csv', methods=['POST'])
def import_csv():
    """Importar CSV del journal (Notion) o de Rithmic (Order History). Detecta formato."""
    file = request.files.get('csv_file')
    if file is None:
        return jsonify({'success': False, 'error': 'Archivo CSV requerido'}), 400
    try:
        result = import_journal_csv(file.stream, file.filename)
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 400
    return jsonify({'success': True, **result})


# ==================================================================
# Subida de capturas (Entradas / Playbooks / Órdenes)
# ==================================================================
ALLOWED_IMG = {'png': 'image/png', 'jpg': 'image/jpeg', 'jpeg': 'image/jpeg',
               'webp': 'image/webp', 'gif': 'image/gif'}


SUPABASE_URL = os.environ.get('SUPABASE_URL', '').rstrip('/')
SUPABASE_SERVICE_KEY = os.environ.get('SUPABASE_SERVICE_KEY', '')
SUPABASE_BUCKET = os.environ.get('SUPABASE_BUCKET', 'screenshots')


def _supabase_storage_ok():
    return bool(SUPABASE_URL and SUPABASE_SERVICE_KEY)


@app.route('/api/uploads', methods=['POST'])
def upload_image():
    """Guarda una imagen en static/uploads y devuelve la URL relativa."""
    file = request.files.get('file')
    if file is None:
        return jsonify({'success': False, 'error': 'Archivo de imagen requerido'}), 400
    ext = file.filename.rsplit('.', 1)[-1].lower() if '.' in (file.filename or '') else ''
    if ext not in ALLOWED_IMG:
        # portapapeles: puede llegar sin nombre — deducir del MIME
        ext = next((e for e, m in ALLOWED_IMG.items() if m == file.mimetype), '')
    if not ext:
        return jsonify({'success': False,
                        'error': 'Formato no permitido (usa PNG, JPG, WEBP o GIF)'}), 400
    import uuid
    name = f"{uuid.uuid4().hex[:12]}.{ext}"
    data = file.read()

    # Persistente (Supabase Storage) cuando esta configurado
    if _supabase_storage_ok():
        try:
            import requests as _rq
            path = name
            put_url = f"{SUPABASE_URL}/storage/v1/object/{SUPABASE_BUCKET}/{path}"
            headers = {
                'Authorization': f'Bearer {SUPABASE_SERVICE_KEY}',
                'apikey': SUPABASE_SERVICE_KEY,
                'Content-Type': file.mimetype or ALLOWED_IMG.get(ext, 'application/octet-stream'),
                'x-upsert': 'true',
            }
            r = _rq.post(put_url, data=data, headers=headers, timeout=30)
            if r.status_code in (200, 201):
                public_url = (f"{SUPABASE_URL}/storage/v1/object/public/"
                              f"{SUPABASE_BUCKET}/{path}")
                return jsonify({'success': True, 'url': public_url})
        except Exception:
            pass

    # Local: archivo en disco
    try:
        UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    file.stream.seek(0)
    file.save(str(UPLOAD_DIR / name))
    return jsonify({'success': True, 'url': f'/static/uploads/{name}'})


@app.route('/api/uploads/delete', methods=['POST'])
@app.route('/api/uploads/<path:name>', methods=['DELETE'])
def delete_uploaded_image(name=None):
    """Elimina un archivo previamente subido (limpieza al borrar registros).
    Acepta JSON {'url': '...'} o path para soportar URLs de Supabase Storage."""
    url = (request.get_json(silent=True) or {}).get('url') if request.is_json else None
    url = url or request.args.get('url') or ''
    if not url and name:
        url = name
    url = url.strip()

    # Supabase Storage
    if _supabase_storage_ok() and SUPABASE_URL and url.startswith(SUPABASE_URL):
        try:
            import requests as _rq
            # Extraer path del objeto dentro del bucket
            marker = f"/object/public/{SUPABASE_BUCKET}/"
            idx = url.find(marker)
            if idx == -1:
                marker = f"/object/{SUPABASE_BUCKET}/"
                idx = url.find(marker)
            if idx != -1:
                obj_path = url[idx + len(marker):]
                del_url = f"{SUPABASE_URL}/storage/v1/object/{SUPABASE_BUCKET}/{obj_path}"
                headers = {'Authorization': f'Bearer {SUPABASE_SERVICE_KEY}',
                           'apikey': SUPABASE_SERVICE_KEY}
                _rq.delete(del_url, headers=headers, timeout=15)
        except Exception:
            pass
        return jsonify({'success': True})

    # Local: name viene del path o del url
    name = url.rsplit('/', 1)[-1]
    if not name:
        return jsonify({'success': False, 'error': 'Archivo no encontrado'}), 404
    target = (UPLOAD_DIR / name).resolve()
    try:
        if target.parent == UPLOAD_DIR.resolve() and target.is_file():
            target.unlink()
    except OSError:
        pass
    return jsonify({'success': True})


# ==================================================================
# Seccion Entradas (Entries) — nota diaria
# ==================================================================
@app.route('/entries')
def page_entries():
    return render_template('entries.html')


def entry_to_dict(e):
    return {
        'id': e.id,
        'date': e.date.strftime('%Y-%m-%d') if e.date else None,
        'time': e.date.strftime('%H:%M') if e.date else None,
        'title': e.title, 'body': e.body, 'mood': e.mood, 'tags': e.tags,
        'screenshot_url': e.screenshot_url,
        'screenshots': _screenshots_list(e.screenshots, e.screenshot_url),
    }


@app.route('/api/entries')
def get_entries():
    session = Session()
    entries = session.query(JournalEntry).order_by(JournalEntry.date.desc()).all()
    payload = [entry_to_dict(e) for e in entries]
    session.close()
    return jsonify(payload)


@app.route('/api/entries/add', methods=['POST'])
def add_entry():
    data = request.json or {}
    session = Session()
    day = parse_es_date(data.get('date')) or datetime.now()
    hour, minute = parse_time(data.get('time'))
    entry = JournalEntry(
        date=day.replace(hour=hour, minute=minute, second=0, microsecond=0),
        title=(data.get('title') or '').strip()[:200] or '(sin titulo)',
        body=data.get('body'),
        mood=(data.get('mood') or 'normal').strip()[:20],
        tags=(data.get('tags') or '').strip()[:200],
        screenshot_url=data.get('screenshot_url'),
        screenshots=_store_screenshots(data),
    )
    session.add(entry)
    session.commit()
    eid = entry.id
    session.close()
    return jsonify({'success': True, 'id': eid})


@app.route('/api/entries/<int:entry_id>', methods=['DELETE', 'PUT'])
def edit_entry(entry_id):
    session = Session()
    entry = session.query(JournalEntry).filter(JournalEntry.id == entry_id).first()
    if entry is None:
        session.close()
        return jsonify({'success': False, 'error': 'Entrada no encontrada'}), 404
    if request.method == 'DELETE':
        session.delete(entry)
        session.commit()
        session.close()
        return jsonify({'success': True})
    data = request.json or {}
    entry.title = (data.get('title') or entry.title or '(sin titulo)')[:200]
    entry.body = data.get('body', entry.body)
    entry.mood = (data.get('mood') or entry.mood or 'normal')[:20]
    entry.tags = (data.get('tags') or entry.tags or '')[:200]
    if 'screenshot_url' in data:
        entry.screenshot_url = data.get('screenshot_url')
    shots = _store_screenshots(data)
    if shots is not None:
        entry.screenshots = shots
    session.commit()
    session.close()
    return jsonify({'success': True})


# ==================================================================
# Seccion Ordenes (Orders)
# ==================================================================
@app.route('/orders')
def page_orders():
    return render_template('orders.html')


@app.route('/api/orders/<int:oid>/screenshot', methods=['PUT'])
def order_screenshot(oid):
    """Adjunta/quita la captura de una orden."""
    session = Session()
    o = session.query(OrderEntry).filter(OrderEntry.id == oid).first()
    if o is None:
        session.close()
        return jsonify({'success': False, 'error': 'Orden no encontrada'}), 404
    o.screenshot_url = (request.json or {}).get('screenshot_url') or None
    shots = _store_screenshots(request.json or {})
    if shots is not None:
        o.screenshots = shots
    session.commit()
    session.close()
    return jsonify({'success': True})


@app.route('/api/orders')
def get_orders():
    session = Session()
    q = session.query(OrderEntry).order_by(OrderEntry.time_filled.desc(),
                                           OrderEntry.time_placed.desc())
    limit = int(request.args.get('limit') or 500)
    rows = [o.__dict__ | {} for o in q.limit(limit).all()]
    session.close()
    payload = []
    for o in rows:
        o.pop('_sa_instance_state', None)
        for k in ('price',):
            if o.get(k) is not None:
                o[k] = float(o[k])
        o['time_placed'] = o['time_placed'].strftime('%Y-%m-%d %H:%M:%S') if o['time_placed'] else None
        o['time_filled'] = o['time_filled'].strftime('%Y-%m-%d %H:%M:%S') if o['time_filled'] else None
        o['created_at'] = o['created_at'].strftime('%Y-%m-%d %H:%M:%S') if o['created_at'] else None
        o['screenshots'] = _screenshots_list(o.get('screenshots'), o.get('screenshot_url'))
        payload.append(o)
    return jsonify(payload)


# ==================================================================
# Seccion Playbook
# ==================================================================
@app.route('/playbook')
def page_playbook():
    return render_template('playbook.html')


@app.route('/api/playbooks')
def get_playbooks():
    session = Session()
    items = session.query(Playbook).order_by(Playbook.created_at.desc()).all()
    session.close()
    return jsonify([{
        'id': p.id, 'name': p.name, 'description': p.description,
        'market': p.market, 'session': p.session,
        'entry_rules': p.entry_rules, 'exit_rules': p.exit_rules,
        'management_rules': p.management_rules, 'status': p.status,
        'color': p.color, 'screenshot_url': p.screenshot_url,
        'screenshots': _screenshots_list(p.screenshots, p.screenshot_url),
    } for p in items])


@app.route('/api/playbooks/add', methods=['POST'])
def add_playbook():
    data = request.json or {}
    if not (data.get('name') or '').strip():
        return jsonify({'success': False, 'error': 'El nombre es obligatorio'}), 400
    session = Session()
    p = Playbook(
        name=data['name'].strip()[:120],
        description=data.get('description'),
        market=(data.get('market') or '').strip()[:80],
        session=(data.get('session') or '').strip()[:30],
        entry_rules=data.get('entry_rules'),
        exit_rules=data.get('exit_rules'),
        management_rules=data.get('management_rules'),
        status=(data.get('status') or 'pruebas').strip()[:20],
        color=(data.get('color') or 'mint').strip()[:20],
        screenshot_url=data.get('screenshot_url'),
        screenshots=_store_screenshots(data),
    )
    session.add(p)
    session.commit()
    pid = p.id
    session.close()
    return jsonify({'success': True, 'id': pid})


@app.route('/api/playbooks/<int:pid>', methods=['DELETE', 'PUT'])
def edit_playbook(pid):
    session = Session()
    p = session.query(Playbook).filter(Playbook.id == pid).first()
    if p is None:
        session.close()
        return jsonify({'success': False, 'error': 'Playbook no encontrado'}), 404
    if request.method == 'DELETE':
        session.delete(p)
        session.commit()
        session.close()
        return jsonify({'success': True})
    data = request.json or {}
    for f in ('name', 'description', 'market', 'session',
              'entry_rules', 'exit_rules', 'management_rules', 'status', 'color',
              'screenshot_url'):
        if f in data:
            setattr(p, f, (str(data[f]).strip()[:120] if f == 'name' else data[f]))
    shots = _store_screenshots(data)
    if shots is not None:
        p.screenshots = shots
    session.commit()
    session.close()
    return jsonify({'success': True})


# ==================================================================
# Seccion Premarket: plan del dia (escenarios + niveles clave).
# El widget flotante del dashboard lee /api/premarket/today.
# ==================================================================
def _json_list(raw):
    try:
        lst = json.loads(raw) if raw else []
    except Exception:
        lst = []
    return lst if isinstance(lst, list) else []


def _clean_scenarios(data):
    out = []
    for s in (data or [])[:12]:
        if not isinstance(s, dict):
            continue
        out.append({
            'title': str(s.get('title') or '').strip()[:80],
            'dir': str(s.get('dir') or 'ANY').strip().upper()[:10],
            'entry': str(s.get('entry') or '').strip()[:20],
            'texto': str(s.get('texto') or '').strip()[:900],
            'si': str(s.get('si') or '').strip()[:600],
            'entonces': str(s.get('entonces') or '').strip()[:600],
        })
    return out


LEVEL_KINDS = {'vah', 'val', 'poc', 'pared', 'nivel', 'otra'}


def _clean_levels(data):
    out = []
    for l in (data or [])[:20]:
        if not isinstance(l, dict):
            continue
        kind = str(l.get('kind') or 'nivel').strip().lower()
        out.append({
            'label': str(l.get('label') or '').strip()[:60],
            'kind': kind if kind in LEVEL_KINDS else 'nivel',
            'price': str(l.get('price') or '').strip()[:20],
            'note': str(l.get('note') or '').strip()[:200],
        })
    return out


def premarket_to_dict(p):
    return {
        'id': p.id,
        'date': p.date.strftime('%Y-%m-%d') if p.date else None,
        'symbol': p.symbol,
        'preferred': p.preferred,
        'contexto': p.contexto,
        'active_idx': p.active_idx,
        'watch': p.watch,
        'screenshots': _screenshots_list(p.screenshots),
        'scenarios': _json_list(p.scenarios),
        'levels': _json_list(p.levels),
    }


@app.route('/premarket')
def page_premarket():
    return render_template('premarket.html')


@app.route('/widget')
def page_widget():
    """Pagina para la ventana de escritorio (pywebview): solo el widget."""
    return render_template('widget.html')


@app.route('/api/widget/open', methods=['POST'])
def open_desktop_widget():
    """Abre la ventana de escritorio SIEMPRE ENCIMA (flota sobre cualquier app)."""
    import subprocess
    import sys
    import os
    here = os.path.dirname(os.path.abspath(__file__))
    script = os.path.join(here, 'desktop_widget.py')
    if not os.path.exists(script):
        return jsonify({'success': False, 'error': 'Falta desktop_widget.py'}), 500
    pyw = os.path.join(os.path.dirname(sys.executable), 'pythonw.exe')
    exe = pyw if os.path.exists(pyw) else sys.executable
    try:
        subprocess.Popen([exe, script], cwd=here)
        return jsonify({'success': True})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@app.route('/api/premarket')
def get_premarket_list():
    session = Session()
    rows = session.query(PremarketPlan).order_by(PremarketPlan.date.desc()).all()
    out = [{'id': p.id, 'date': p.date.strftime('%Y-%m-%d') if p.date else None,
            'symbol': p.symbol, 'preferred': p.preferred} for p in rows]
    session.close()
    return jsonify(out)


@app.route('/api/premarket/today')
def get_premarket_today():
    """Plan de hoy (o el mas reciente si hoy no hay) para el widget flotante."""
    session = Session()
    today = datetime.now().date()
    p = session.query(PremarketPlan).filter(
        PremarketPlan.date >= datetime.combine(today, datetime.min.time()),
        PremarketPlan.date < datetime.combine(today, datetime.min.time()) + timedelta(days=1),
    ).order_by(PremarketPlan.updated_at.desc()).first()
    is_today = p is not None
    if p is None:
        p = session.query(PremarketPlan).order_by(PremarketPlan.date.desc()).first()
    out = premarket_to_dict(p) if p else None
    session.close()
    return jsonify({'is_today': is_today, 'plan': out})


@app.route('/api/premarket/<int:pid>')
def get_premarket(pid):
    session = Session()
    p = session.query(PremarketPlan).filter(PremarketPlan.id == pid).first()
    session.close()
    if p is None:
        return jsonify({'success': False, 'error': 'Plan no encontrado'}), 404
    return jsonify(premarket_to_dict(p))


@app.route('/api/premarket/add', methods=['POST'])
def add_premarket():
    data = request.json or {}
    day = parse_es_date(data.get('date')) or datetime.now()
    session = Session()
    p = PremarketPlan(
        date=day,
        symbol=(data.get('symbol') or 'NQ').strip().upper()[:20],
        preferred=(data.get('preferred') or '').strip()[:80] or None,
        contexto=data.get('contexto'),
        active_idx=int(data.get('active_idx')) if data.get('active_idx') is not None else None,
        watch=data.get('watch'),
        screenshots=_store_screenshots(data),
        scenarios=json.dumps(_clean_scenarios(data.get('scenarios')), ensure_ascii=False),
        levels=json.dumps(_clean_levels(data.get('levels')), ensure_ascii=False),
    )
    session.add(p)
    session.commit()
    pid = p.id
    session.close()
    return jsonify({'success': True, 'id': pid})


@app.route('/api/premarket/<int:pid>', methods=['PUT', 'DELETE'])
def edit_premarket(pid):
    session = Session()
    p = session.query(PremarketPlan).filter(PremarketPlan.id == pid).first()
    if p is None:
        session.close()
        return jsonify({'success': False, 'error': 'Plan no encontrado'}), 404
    if request.method == 'DELETE':
        session.delete(p)
        session.commit()
        session.close()
        return jsonify({'success': True})
    data = request.json or {}
    if 'date' in data:
        try:
            day = parse_es_date(data.get('date'))
            if day:
                p.date = day
        except Exception:
            pass
    if 'symbol' in data:
        p.symbol = (str(data['symbol']) or 'NQ').strip().upper()[:20]
    if 'preferred' in data:
        p.preferred = (str(data.get('preferred') or '').strip()[:80]) or None
    if 'contexto' in data:
        p.contexto = data.get('contexto')
    if 'watch' in data:
        p.watch = data.get('watch')
    shots = _store_screenshots(data)
    if shots is not None:
        p.screenshots = shots
    if 'scenarios' in data:
        p.scenarios = json.dumps(_clean_scenarios(data.get('scenarios')), ensure_ascii=False)
    if 'levels' in data:
        p.levels = json.dumps(_clean_levels(data.get('levels')), ensure_ascii=False)
    if 'active_idx' in data:
        p.active_idx = int(data['active_idx']) if data.get('active_idx') is not None else None
    p.updated_at = datetime.now()
    session.commit()
    session.close()
    return jsonify({'success': True})


# ==================================================================
# Seccion Cuentas (Accounts: live / prop / forward / paper + payouts)
# ==================================================================
@app.route('/accounts')
def page_accounts():
    return render_template('accounts.html')


@app.route('/api/accounts')
def get_accounts():
    session = Session()
    accounts = session.query(Account).order_by(Account.created_at.desc()).all()
    payouts = session.query(Payout).order_by(Payout.created_at.desc()).all()
    conns = session.query(BrokerConnection).all()
    session.close()
    return jsonify({
        'accounts': [{
            'id': a.id, 'name': a.name, 'category': a.category,
            'firm_broker': a.firm_broker, 'external_id': a.external_id,
            'environment': a.environment, 'status': a.status,
            'balance': float(a.balance) if a.balance is not None else None,
            'initial_balance': float(a.initial_balance) if a.initial_balance is not None else None,
            'notes': a.notes, 'is_synced': bool(a.is_synced),
        } for a in accounts],
        'payouts': [{
            'id': p.id, 'account_id': p.account_id, 'amount': float(p.amount or 0),
            'paid_at': p.paid_at, 'status': p.status, 'notes': p.notes,
        } for p in payouts],
        'connections': [{
            'id': c.id, 'provider': c.provider, 'firm_name': c.firm_name,
            'environment': c.environment, 'account_ids': c.account_ids,
            'account_names': c.account_names, 'status': c.status,
            'last_error': c.last_error,
            'last_sync_at': c.last_sync_at.strftime('%Y-%m-%d %H:%M:%S') if c.last_sync_at else None,
        } for c in conns],
    })


@app.route('/api/accounts/add', methods=['POST'])
def add_account():
    data = request.json or {}
    name = (data.get('name') or '').strip()
    if not name:
        return jsonify({'success': False, 'error': 'Nombre de cuenta obligatorio'}), 400
    session = Session()
    a = Account(
        name=name[:120],
        category=(data.get('category') or 'paper').strip()[:20],
        firm_broker=(data.get('firm_broker') or '').strip()[:120],
        external_id=(data.get('external_id') or '').strip()[:80],
        environment=(data.get('environment') or 'demo').strip()[:10],
        status=(data.get('status') or '').strip()[:30],
        balance=parse_number(data.get('balance')),
        initial_balance=parse_number(data.get('initial_balance')),
        notes=(data.get('notes') or '').strip()[:500],
    )
    session.add(a)
    session.commit()
    aid = a.id
    session.close()
    return jsonify({'success': True, 'id': aid})


@app.route('/api/accounts/<int:aid>', methods=['DELETE'])
def delete_account(aid):
    session = Session()
    a = session.query(Account).filter(Account.id == aid).first()
    if a:
        session.delete(a)
        session.commit()
    session.close()
    return jsonify({'success': True})


@app.route('/api/payouts/add', methods=['POST'])
def add_payout():
    data = request.json or {}
    amount = parse_number(data.get('amount'))
    if amount is None or not data.get('account_id'):
        return jsonify({'success': False, 'error': 'Cuenta y monto obligatorios'}), 400
    session = Session()
    p = Payout(
        account_id=int(data['account_id']),
        amount=amount,
        paid_at=(data.get('paid_at') or datetime.now().strftime('%Y-%m-%d'))[:10],
        status=(data.get('status') or 'pagado').strip()[:20],
        notes=(data.get('notes') or '').strip()[:300],
    )
    session.add(p)
    session.commit()
    pid = p.id
    session.close()
    return jsonify({'success': True, 'id': pid})


# ==================================================================
# Integraciones — Tradovate (metodologia DT Terminal, opcion local)
#   POST /api/integrations/tradovate/connect         -> valida credenciales y lista cuentas
#   POST /api/integrations/tradovate/link-accounts   -> guarda conexion (elegistes cuentas)
#   POST /api/integrations/tradovate/sync            -> trae fills -> orders + trades (FIFO)
#   GET  /api/integrations/tradovate/connections     -> lista conexiones
#   DELETE /api/integrations/tradovate/connections/<id>
# ==================================================================
@app.route('/api/integrations/tradovate/connect', methods=['POST'])
def tradovate_connect():
    """Valida login y devuelve cuentas disponibles (equivale a attempt-accounts de DT)."""
    from tradovate_import import TradovateClient, AuthError, ThrottleError
    data = request.json or {}
    name = (data.get('username') or '').strip()
    password = data.get('password') or ''
    environment = (data.get('environment') or 'demo').strip().lower()
    if not name or not password:
        return jsonify({'success': False, 'error': 'Usuario y contrasena obligatorios'}), 400
    cli = TradovateClient(environment=environment, name=name, password=password,
                          api_cid=data.get('api_cid') or None,
                          api_sec=data.get('api_sec') or None)
    try:
        accounts = cli.accounts()
    except ThrottleError as th:
        msg = ('Tradovate puso un CAPTCHA temporal por varios intentos seguidos. '
               'Ya reintentamos automáticamente sin éxito; espera 5–15 min '
               '(cada intento va a raya reinicia el bloqueo). Úsalo una vez '
               'en la web de Lucid/Tradovate si sigue igual.')
        return jsonify({'success': False, 'error': msg, 'throttled': True}), 429
    except AuthError as e:
        return jsonify({'success': False, 'error': str(e)}), 401
    except Exception as e:
        return jsonify({'success': False, 'error': f'No se pudo contactar Tradovate: {e}'}), 502
    return jsonify({'success': True, 'environment': environment,
                    'accounts': accounts or []})


@app.route('/api/integrations/tradovate/link-accounts', methods=['POST'])
def tradovate_link():
    data = request.json or {}
    from tradovate_import import cred_b64, _b64
    ids = [str(i) for i in (data.get('account_ids') or [])]
    if not ids:
        return jsonify({'success': False, 'error': 'Selecciona al menos una cuenta'}), 400
    u_b64, p_b64 = cred_b64((data.get('username') or '').strip(), data.get('password') or '')
    c_b64, s_b64 = _b64(data.get('api_cid') or ''), _b64(data.get('api_sec') or '')
    session = Session()
    conn = BrokerConnection(
        provider='tradovate',
        firm_name=(data.get('firm_name') or 'Lucid Trading').strip()[:120],
        environment=(data.get('environment') or 'demo').strip().lower()[:10],
        username_b64=u_b64, password_b64=p_b64,
        api_cid_b64=c_b64, api_sec_b64=s_b64,
        account_ids=','.join(ids)[:300],
        account_names=','.join((data.get('account_names') or []))[:500],
        status='connected',
    )
    session.add(conn)
    session.flush()
    for i, ext_id in enumerate(ids):
        ext_name = (data.get('account_names') or [''])[i] or ''
        session.add(Account(
            name=(ext_name or f"{conn.firm_name} #{ext_id}")[:120],
            category='prop',
            firm_broker=conn.firm_name,
            external_id=str(ext_id)[:80],
            environment=conn.environment,
            balance=parse_number((data.get('balances') or {}).get(str(ext_id))),
            initial_balance=parse_number(data.get('initial_balance')),
            is_synced=1,
        ))
    session.commit()
    saved = {'connection_id': conn.id, 'firm': conn.firm_name, 'accounts': ids}
    session.close()
    return jsonify({'success': True, **saved})


@app.route('/api/integrations/tradovate/connections', methods=['GET'])
def tradovate_connections():
    session = Session()
    conns = session.query(BrokerConnection).all()
    session.close()
    return jsonify([{
        'id': c.id, 'provider': c.provider, 'firm_name': c.firm_name,
        'environment': c.environment, 'account_ids': c.account_ids,
        'account_names': c.account_names, 'status': c.status,
        'last_error': c.last_error,
        'last_sync_at': c.last_sync_at.strftime('%Y-%m-%d %H:%M:%S') if c.last_sync_at else None,
    } for c in conns])


@app.route('/api/integrations/tradovate/connections/<int:cid>', methods=['DELETE'])
def tradovate_disconnect(cid):
    session = Session()
    conn = session.query(BrokerConnection).filter(BrokerConnection.id == cid).first()
    if conn is None:
        session.close()
        return jsonify({'success': False, 'error': 'Conexion no encontrada'}), 404
    session.query(Account).filter(
        Account.external_id.in_([x for x in (conn.account_ids or '').split(',') if x]),
        Account.is_synced == 1).delete(synchronize_session=False)
    session.delete(conn)
    session.commit()
    session.close()
    return jsonify({'success': True})


def _upsert_orders(session, orders, connection_id):
    """Inserta ordenes nuevas evitando duplicados por external_id."""
    existing = {
        o.external_id for o in session.query(OrderEntry).filter(
            OrderEntry.external_id.isnot(None)).all()
    }
    added = 0
    for o in orders:
        ext = str(o.get('order_id') or '')
        if ext and ext in existing:
            continue
        session.add(OrderEntry(
            external_id=ext[:80] or None,
            connection_id=connection_id,
            account_external_id=str(o.get('account_id') or '')[:80],
            account_name=o.get('account_name'),
            symbol=(o.get('symbol') or 'N/A')[:30],
            side=('BUY' if str(o.get('side', 'B')).upper().startswith('B') else 'SELL'),
            qty=int(o.get('qty') or 0),
            price=o.get('price'),
            order_type=o.get('order_type'),
            status=(o.get('status') or '')[:30],
            filled_qty=o.get('filled_qty'),
            time_placed=o.get('time_placed'),
            time_filled=o.get('time_filled'),
            commission=o.get('commission'),
        ))
        added += 1
    return added


def _fills_to_orders_payload(fills, contracts_map, account_names):
    from datetime import datetime as _dt
    rows = []
    for f in fills:
        cid = f.get('contractId')
        sym = trades_symbol(contracts_map, cid)
        raw = f.get('actionDate') or None
        t = None
        if raw:
            try:
                t = _dt.fromisoformat(raw.replace('Z', '+00:00')).replace(tzinfo=None)
            except Exception:
                t = None
        rows.append({
            'order_id': f.get('id') or f.get('orderId'),
            'account_id': f.get('accountId'),
            'account_name': account_names.get(f.get('accountId'), ''),
            'symbol': sym,
            'side': f.get('buySell') or 'Buy',
            'qty': int(f.get('qty') or 0),
            'price': float(f.get('price') or 0) or None,
            'status': 'Filled',
            'time_placed': t, 'time_filled': t,
            'commission': f.get('commissionCharge') or f.get('commission'),
        })
    return rows


def trades_symbol(contracts_map, cid):
    return (contracts_map.get(cid, {}).get('symbol')
            or (contracts_map.get(cid, {}).get('name') or 'N/A').split()[0].upper())


@app.route('/api/integrations/tradovate/sync', methods=['POST'])
def tradovate_sync():
    """Sincroniza (full o incremental) fills -> orders + trades. Cadencia hourly."""
    from rithmic_import import fills_to_trades
    from tradovate_import import (TradovateClient, tradovate_fills_to_uniform,
                                  _unb64)
    session = Session()
    conns = session.query(BrokerConnection).filter(
        BrokerConnection.status == 'connected').all()
    summary = []
    trade_existing = {
        (t.date.strftime('%Y-%m-%d %H:%M:%S'), t.pair, float(t.pnl or 0))
        for t in session.query(Trade).all()
    }
    for conn in conns:
        username, password = _unb64(conn.username_b64), _unb64(conn.password_b64)
        cli = TradovateClient(
            environment=conn.environment, name=username, password=password,
            api_cid=_unb64(getattr(conn, 'api_cid_b64', '')) or None,
            api_sec=_unb64(getattr(conn, 'api_sec_b64', '')) or None)
        ids = [int(x) for x in (conn.account_ids or '').split(',') if x.strip().isdigit()]
        if not ids:
            summary.append({'connection': conn.id, 'error': 'sin cuentas vinculadas'})
            continue
        try:
            fills_raw = cli.fills(ids, since=conn.last_sync_at.strftime(
                '%Y-%m-%dT%H:%M:%S') if conn.last_sync_at else None)
            cids = sorted({f.get('contractId') for f in fills_raw
                           if f.get('contractId') is not None})
            cmap = cli.contracts(cids)
            # nombres de cuenta para Orders
            accounts = cli.accounts()
            account_names = {a['id']: a['name'] for a in accounts}
            fills = tradovate_fills_to_uniform(fills_raw, cmap)
            # 1) Orders (todas)
            payload_orders = _fills_to_orders_payload(fills_raw, cmap, account_names)
            added_orders = _upsert_orders(session, payload_orders, conn.id)
            # 2) Trades FIFO (solo fills de las cuentas vinculadas)
            new_trades = 0
            for t in fills_to_trades(fills):
                et = t['exit_time'] or t['entry_time'] or datetime.now()
                key = (et.strftime('%Y-%m-%d %H:%M:%S'), t['symbol'], t['pnl'])
                if key in trade_existing:
                    continue
                trade_existing.add(key)
                session.add(Trade(
                    date=et,
                    pair=t['symbol'].upper(),
                    type_=t['side'],
                    result='WIN' if t['pnl'] > 0 else ('LOSS' if t['pnl'] < 0 else 'BE'),
                    session='OTRA',
                    setup=conn.firm_name or 'TRADOVATE',
                    pnl=round(t['pnl'], 2),
                    entry_price=t['entry_price'],
                    exit_price=t['exit_price'],
                    volume=t['qty'],
                    notes=f"Auto-sync Tradovate ({conn.environment}) · "
                          f"in={t['entry_time']} out={t['exit_time']}",
                ))
                new_trades += 1
            # 3) Balances en cuentas sincronizadas
            for a in session.query(Account).filter(Account.is_synced == 1).all():
                if str(a.external_id) in ids:
                    info = next((x for x in accounts if str(x['id']) == str(a.external_id)), None)
                    if info and info.get('balance') is not None:
                        a.balance = float(info['balance'])
            conn.last_sync_at = datetime.utcnow()
            conn.status = 'connected'
            conn.last_error = None
            session.commit()
            summary.append({'connection': conn.id, 'fills': len(fills),
                            'orders': added_orders, 'trades': new_trades})
        except Exception as e:
            conn.status = 'error'
            conn.last_error = str(e)[:290]
            session.commit()
            summary.append({'connection': conn.id, 'error': str(e)[:290]})
    session.close()
    return jsonify({'success': True, 'summary': summary})


if __name__ == '__main__':

    # --------------------------------------------------------------
    # Watcher: importa automaticamente los CSV que entren a imports/
    # (exports de Order History de R|Trader Pro, o CSVs del journal)
    # --------------------------------------------------------------
    import threading
    import time

    IMPORT_DIR = ROOT_DIR / 'imports'
    IMPORT_DIR.mkdir(exist_ok=True)

    def watch_imports():
        seen = {}  # nombre -> mtime observado
        while True:
            time.sleep(15)
            try:
                files = sorted(IMPORT_DIR.glob('*.csv'))
            except OSError:
                continue
            for path in files:
                try:
                    mtime = path.stat().st_mtime
                except OSError:
                    continue
                if seen.get(path.name) != mtime:
                    seen[path.name] = mtime  # esperar estabilidad en la 2a pasada
                    continue
                try:
                    text = path.read_text(encoding='utf-8-sig', errors='replace')
                    result = import_any_csv(text, path.name)
                    ok = result['imported'] > 0 or result['skipped'] > 0
                    dest = (IMPORT_DIR / 'procesados') if ok else (IMPORT_DIR / 'errores')
                    dest.mkdir(exist_ok=True)
                    tag = datetime.now().strftime('%Y%m%d_%H%M%S')
                    path.rename(dest / f'{tag}_{path.name}')
                    if result['imported']:
                        print(f"[auto-import] {path.name}: +{result['imported']} trades "
                              f"({result['skipped']} duplicados)")
                    else:
                        print(f"[auto-import] {path.name}: nada nuevo "
                              f"({result['skipped']} duplicados)")
                except Exception as e:
                    print(f'[auto-import] error con {path.name}: {e}')

    threading.Thread(target=watch_imports, daemon=True).start()
    print(f'[auto-import] vigilando carpeta: {IMPORT_DIR}')
    print(f'* GexJournal corriendo en http://127.0.0.1:5000  (DB: {DB_PATH})')
    app.run(debug=True, host='0.0.0.0', port=5000)
