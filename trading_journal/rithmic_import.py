"""
GexJournal — Parser del Order History CSV de R | Trader Pro (Rithmic).

R|Trader export solo escribe las columnas visibles del grid, por lo que el
parser hace matching tolerante de encabezados. Mantiene solo la seccion
"Completed Orders" (con fills), filtra canceladas/rechazadas y empareja los
fills por simbolo (FIFO) en round-trips de trading con su PnL calculado.

Luego puede volcarse al modelo Trade de app.py.
"""

import csv
import re
import io
from datetime import datetime

# Valor en USD por punto del futuro (micros y minis principales)
POINT_VALUE = {
    'MNQ': 2.0, 'NQ': 20.0, 'MES': 5.0, 'ES': 50.0,
    'MYM': 2.0, 'YM': 5.0, 'M2K': 2.0, 'RTY': 50.0,
    'MCL': 10.0, 'CL': 100.0, 'MBT': 2.0, 'BTC': 10.0,
    'MGC': 10.0, 'GC': 100.0, 'MSI': 5.0, 'SI': 50.0,
    'MMRP': 2.0, 'M6E': 2.0, 'M6B': 2.0, 'M6A': 10.0,
}
DEFAULT_POINT_VALUE = 2.0

# Encabezados esperables del export (fuzzy match, lowercase)
COL_PATTERNS = {
    'account':   ('account',),
    'status':    ('status',),
    'side':      ('buy/sell', 'side', 'b/s'),
    'symbol':    ('symbol', 'instrument', 'contract'),
    'qty_order': ('qty to fill', 'qty', 'quantity'),
    'qty_fill':  ('qty filled', 'filled qty', 'qty fill'),
    'avg_price': ('avg fill price', 'avg price', 'average fill price', 'fill price'),
    'orderno':   ('order number', 'orderid', 'order id'),
    'create':    ('create time', 'created time'),
    'update':    ('update time', 'fill time', 'updated time'),
    'commission': ('commission', 'commission fill rate', 'commission rate'),
    'remarks':   ('remarks', 'comment'),
}

FILLED_STATUSES = {'filled', 'fill', 'completed', 'complete'}


def _norm_header(h):
    return re.sub(r'\s+', ' ', str(h or '')).strip().lower()


def _match_columns(fieldnames):
    """Devuelve {clave_logica: nombre_real_de_columna}."""
    norm = {_norm_header(f): f for f in fieldnames}
    found = {}
    for key, patterns in COL_PATTERNS.items():
        for p in patterns:
            if p in norm:
                found[key] = norm[p]
                break
        else:
            # match parcial, ej "Update Time (EST)"
            for nh, real in norm.items():
                if any(nh.startswith(p) for p in patterns):
                    found[key] = real
                    break
    return found


def parse_number(s):
    if s is None:
        return None
    s = str(s).strip().replace(',', '').replace('$', '')
    if not s or s.startswith('+'):
        pass
    try:
        return float(s.replace('(', '-').replace(')', ''))
    except ValueError:
        return None


def parse_fill_time(row, cols):
    for key in ('update', 'create'):
        raw = row.get(cols.get(key, ''), '') if cols.get(key) else ''
        raw = str(raw).strip()
        # ej "2026-11-06 10:14:32.123" o "2026-11-06 10:14"
        if raw:
            raw_clean = raw.rstrip('EST PDT CST CDT EDT UTC').strip()
            for fmt in ('%Y-%m-%d %H:%M:%S.%f', '%Y-%m-%d %H:%M:%S',
                        '%Y-%m-%d %H:%M', '%m/%d/%Y %H:%M:%S', '%d/%m/%Y %H:%M:%S'):
                try:
                    return datetime.strptime(raw_clean[:19 + 3], fmt)
                except ValueError:
                    continue
    return None


def _is_completed_section(row, found):
    """Detecta si la fila pertenece a 'Completed Orders' (o no hay secciones)."""
    acct = row.get(found.get('account', ''), '') if found.get('account') else ''
    return True  # el filtrado real es por status; secciones se detectan abajo


def extract_completed_rows(text):
    """Extrae las filas de las secciones del export de R|Trader Pro.

    El CSV trae bloques con su propio encabezado:
        Working Orders ... / Completed Orders ...
    Devuelve {'working': [...], 'completed': [...]} con dicts por fila.
    """
    blocks = []          # [(seccion, [lineas]), ...]
    cur_sec, cur_lines = None, []

    def flush():
        nonlocal cur_sec, cur_lines
        if cur_lines:
            blocks.append((cur_sec, cur_lines))
        cur_lines = []

    for ln in text.splitlines():
        low = ln.strip().lower()
        if low.startswith('working orders') or low.startswith('completed orders'):
            flush()
            cur_sec = 'working' if low.startswith('working orders') else 'completed'
            continue
        if low.startswith('order history') and ',' not in low:
            flush()
            cur_sec = None
            continue
        cur_lines.append(ln)
    flush()

    parsed = {'working': [], 'completed': []}
    for sec, lines_blk in blocks:
        data = [r for r in csv.reader(io.StringIO('\n'.join(lines_blk)))
                if any(c.strip() for c in r)]
        header_idx = next((i for i, r in enumerate(data)
                           if any('symbol' in c.lower() for c in r)), None)
        if header_idx is None:
            continue
        fields = [c.strip() for c in data[header_idx]]
        for r in data[header_idx + 1:]:
            if len(r) >= len(fields):
                parsed[sec].append(dict(zip(fields, r)))
    return parsed


def fills_to_trades(fills):
    """Empareja fills por simbolo en round-trips FIFO y calcula PnL."""
    trades = []
    by_symbol = {}
    for f in fills:
        by_symbol.setdefault(f['symbol'], []).append(f)

    for symbol, fs in by_symbol.items():
        value = POINT_VALUE.get(symbol.upper(), DEFAULT_POINT_VALUE)
        queue = []  # contratos abiertos: {'side': 1(long)/-1(short), 'price': float, 'time': dt}

        for f in fs:
            side = 1 if f['side'].upper().startswith('B') else -1
            qty = int(f['qty'])
            price = f['price']
            t = f['time']
            for _ in range(qty):
                if queue and queue[-1]['side'] != side:
                    opening = queue.pop()
                    # PnL del contrato cerrado
                    if opening['side'] == 1:   # long cerrado con venta
                        pnl = (price - opening['price']) * value
                    else:                       # short cerrado con compra
                        pnl = (opening['price'] - price) * value
                    trades.append({
                        'symbol': symbol,
                        'side': 'LONG' if opening['side'] == 1 else 'SHORT',
                        'qty': 1,
                        'entry_price': opening['price'],
                        'exit_price': price,
                        'entry_time': opening['time'],
                        'exit_time': t,
                        'pnl': pnl,
                    })
                else:
                    queue.append({'side': side, 'price': price, 'time': t})

        # posiciones abiertas quedan en queue: se ignoran hasta tener su exit
        # (para diario diario esto significa que el trade sigue abierto)
    return trades


def parse_rithmic_csv(text):
    """CSV de R|Trader Pro -> trades concretados.

    Devuelve lista de dicts: date, time, pair, type_, pnl, volume,
    entry_price, exit_price, entry_time, exit_time.
    """
    parsed = extract_completed_rows(text)
    rows = parsed['completed'] + parsed['working']
    if not rows:
        # archivo sin secciones: probar como CSV plano unico
        rdr = csv.reader(io.StringIO(text))
        data = [r for r in rdr if any(c.strip() for c in r)]
        header_idx = next((i for i, r in enumerate(data)
                          if any('symbol' in c.lower() for c in r)), None)
        if header_idx is None:
            return []
        fields = [c.strip() for c in data[header_idx]]
        rows = [dict(zip(fields, r)) for r in data[header_idx + 1:] if len(r) == len(fields)]
        if not rows:
            return []

    cols = _match_columns(rows[0].keys())
    if 'symbol' not in cols or ('side' not in cols):
        return []

    fills = []
    for row in rows:
        status = _norm_header(row.get(cols.get('status', ''), '')).strip()
        if status and status not in FILLED_STATUSES:
            continue
        qty = parse_number(row.get(cols.get('qty_fill', ''), '')) if cols.get('qty_fill') else None
        if qty is None:
            qty = parse_number(row.get(cols.get('qty_order', ''), ''))
        price = parse_number(row.get(cols.get('avg_price', ''), '')) if cols.get('avg_price') else None
        if not qty or price is None:
            continue
        fills.append({
            'symbol': str(row.get(cols['symbol'], '')).strip().split()[0] if str(row.get(cols['symbol'], '')).strip() else 'N/A',
            'side': str(row.get(cols.get('side', ''), 'B')).strip() or 'B',
            'qty': int(qty),
            'price': price,
            'time': parse_fill_time(row, cols),
        })
    if not fills:
        return []

    fills.sort(key=lambda f: (f['time'] or datetime.min))
    trades = fills_to_trades(fills)

    out = []
    for t in trades:
        et = t['exit_time'] or t['entry_time'] or datetime.now()
        out.append({
            'date': et.strftime('%Y-%m-%d'),
            'time': et.strftime('%H:%M:%S') if (t['exit_time'] or t['entry_time']) else '',
            'pair': t['symbol'],
            'type_': t['side'],
            'pnl': round(t['pnl'], 2),
            'volume': t['qty'],
            'entry_price': t['entry_price'],
            'exit_price': t['exit_price'],
            'entry_time': t['entry_time'].strftime('%Y-%m-%d %H:%M:%S') if t['entry_time'] else None,
            'exit_time': t['exit_time'].strftime('%Y-%m-%d %H:%M:%S') if t['exit_time'] else None,
        })
    return out
