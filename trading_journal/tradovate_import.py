"""
GexJournal — Cliente API de Tradovate (metodologia DT Terminal, opcion "credenciales").

DT Terminal conecta cuentas de props de futuros (Lucid, NinjaTrader, ...) a traves
del conector "tradovate". En vez del OAuth hospedado en el server central de DT,
GexJournal usa la API publica de Tradovate con EL PROPIO LOGIN del usuario:

    LIVE: https://api.tradovate.com
    DEMO: https://demo-api.tradovate.com      (props normalmente usan demo)

    POST /v1/auth/accesstoken  {name, password, appName, appVersion, cid, deviceId}
    GET  /v1/account/list                       -> cuentas del login (incl. props)
    GET  /v1/fill/list?accountIds=1,2           -> fills
    GET  /v1/contract/list?ids=42,43            -> nombres de contrato
    GET  /v1/order/list?accountIds=1            -> ordenes
    GET  /v1/cashBalance/list                   -> balances

Los fills se emparejan FIFO con las mismas utilidades del importador Rithmic
(OPTION 1 hecha en local, sin backend central) — DT solo lee, nunca manda ordenes:
GexJournal tampoco.
"""

import base64
import time
import requests

LIVE_BASE = 'https://live.tradovateapi.com/v1'
DEMO_BASE = 'https://demo.tradovateapi.com/v1'

APP_NAME = 'GexJournal'
APP_VERSION = '1.0.0'
DEVICE_ID = 'GexJournalLocal001'
TIMEOUT = 25


def _b64(s):
    """Ofusca credenciales antes de guardarlas en la DB local."""
    return base64.b64encode(str(s or '').encode('utf-8')).decode('ascii')


def _unb64(s):
    try:
        return base64.b64decode(str(s or '').encode('ascii')).decode('utf-8')
    except Exception:
        return ''


def base_for(environment):
    env = str(environment or 'demo').lower()
    return LIVE_BASE if env in ('live', 'produccion', 'real') else DEMO_BASE


# ----------------------------------------------------------------------
# Sesion / token
# ----------------------------------------------------------------------
class TradovateClient:
    """Cliente minimo: login token + lecturas solo-lectura."""

    def __init__(self, environment='demo', name='', password='', api_cid=None, api_sec=None):
        self.base = base_for(environment)
        self.environment = env_norm(environment)
        self.name = name
        self.password = password
        self.api_cid = api_cid        # opcional: ID de API key de Tradovate
        self.api_sec = api_sec        # opcional: secret de la API key
        self.token = None
        self.token_expiry = 0

    # ---------------- auth ----------------
    def authenticate(self, max_retries=3, max_wait=60):
        """Login con reintento automatico del p-ticket de Tradovate.

        Tradovate devueve {'p-ticket','p-time','p-captcha'} cuando hay rate limit.
        La doc oficial marca esperar p-time y reenviar; con captcha conviene
        repetir unas veces. Total acotado a `max_wait` segundos.
        """
        payload = self._auth_payload()
        waited = 0
        for attempt in range(1, max_retries + 1):
            r = requests.post(
                f'{self.base}/auth/accesstokenrequest',
                json=payload,
                headers={'Content-Type': 'application/json',
                         'Accept': 'application/json'},
                timeout=TIMEOUT,
            )
            if r.status_code in (401, 403):
                raise AuthError('credenciales rechazadas por Tradovate '
                                f'({r.status_code}): {r.text[:160]}')
            r.raise_for_status()
            data = r.json() or {}
            body = data.get('body') if isinstance(data.get('body'), dict) else {}
            self.token = data.get('accessToken') or body.get('accessToken')
            if self.token:
                self.token_expiry = time.time() + 60 * 60   # revalidar a la hora (cadencia hourly)
                return self.token

            # --- respuestas de control de Tradovate (rate limit / captcha / 2FA) ---
            msg = str(data.get('p-message') or data.get('errorText') or '')
            low = msg.lower()
            if 'p-ticket' in data and ('rate limit' in low or 'throttl' in low
                                       or 'captcha' in low or 'p-captcha' in data):
                wait = min(int(data.get('p-time') or 15),
                           max_wait - waited if max_wait > waited else 0)
                if attempt >= max_retries or wait <= 0:
                    raise ThrottleError(wait=data.get('p-time') or 15,
                                        captcha=bool(data.get('p-captcha')))
                time.sleep(wait)          # reintento pedido por Tradovate (p-ticket flow)
                waited += wait
                continue
            if 'incorrect username' in low or 'incorrect password' in low:
                raise AuthError('Usuario o contraseña incorrectos — Tradovate distingue '
                                'mayúsculas/minúsculas. Usa el login de la plataforma '
                                '(email/usuario web), no el spec de una cuenta.')
            if msg:
                raise AuthError(f'Tradovate: {msg[:240]}')
            raise AuthError(f'respuesta de auth inesperada: {str(data)[:240]}')
        raise ThrottleError(wait=30, captcha=True)

    def _auth_payload(self):
        payload = {
            'name': self.name,
            'password': self.password,
            'appId': APP_NAME,
            'appVersion': APP_VERSION,
            'deviceId': DEVICE_ID,
        }
        if self.api_cid:
            try:
                payload['cid'] = int(self.api_cid)
            except (TypeError, ValueError):
                raise AuthError('La clave de API (cid) debe ser numérica')
            if self.api_sec:
                payload['sec'] = self.api_sec
        return payload

    def token_ok(self):
        return bool(self.token) and time.time() < self.token_expiry

    def _headers(self):
        if not self.token_ok():
            self.authenticate()
        return {'Authorization': f'Bearer {self.token}'}

    # ---------------- lecturas ----------------
    def _get(self, path, **params):
        r = requests.get(
            f'{self.base}{path}',
            headers=self._headers(),
            params={k: v for k, v in params.items() if v},
            timeout=TIMEOUT,
        )
        if r.status_code == 401:
            self.authenticate()           # una vez mas
            r = requests.get(f'{self.base}{path}', headers=self._headers(),
                             params={k: v for k, v in params.items() if v},
                             timeout=TIMEOUT)
        r.raise_for_status()
        return r.json()

    def accounts(self):
        """Cuentas del login con balance de canje cuando exista."""
        accounts = self._get('/account/list')
        out = []
        try:
            balances = self._get('/cashBalance/list')
            by_acct = {}
            for b in balances if isinstance(balances, list) else []:
                aid = b.get('accountId')
                if aid is not None:
                    by_acct[aid] = b
        except Exception:
            by_acct = {}
        for a in accounts if isinstance(accounts, list) else []:
            aid = a.get('id')
            bal = by_acct.get(aid, {})
            out.append({
                'id': aid,
                'name': a.get('name'),
                'type': a.get('type'),
                'active': a.get('active'),
                'spec': a.get('spec'),
                'risk_status': a.get('riskStatus'),
                'balance': bal.get('balance'),
            })
        return out

    def fills(self, account_ids, since=None):
        """Fills de las cuentas dadas. `since` = ISO o timestamp tuple API."""
        ids = ','.join(str(a) for a in account_ids)
        params = {'accountIds': ids}
        if since:
            params['startDate'] = since
        data = self._get('/fill/list', **params)
        if not isinstance(data, list):
            return []
        return data

    def contracts(self, contract_ids):
        """{id -> {name, symbol}} para rotular fills."""
        ids = ','.join(str(c) for c in contract_ids)
        if not ids:
            return {}
        data = self._get('/contract/list', ids=ids)
        out = {}
        for c in data if isinstance(data, list) else []:
            out[c.get('id')] = {
                'name': c.get('name'),
                'symbol': (c.get('name') or 'N/A').split('-')[0].upper(),
            }
        return out

    def orders(self, account_ids, since=None):
        ids = ','.join(str(a) for a in account_ids)
        params = {'accountIds': ids}
        if since:
            params['startDate'] = since
        data = self._get('/order/list', **params)
        if not isinstance(data, list):
            return []
        return data


def env_norm(environment):
    env = str(environment or 'demo').lower()
    return 'live' if env in ('live', 'produccion', 'real') else 'demo'


class AuthError(Exception):
    pass


class ThrottleError(Exception):
    """Tradovate impuso rate-limit (p-ticket) — reintenta en `wait` segundos."""
    def __init__(self, wait=15, captcha=False):
        self.wait = int(wait or 15)
        self.captcha = bool(captcha)
        super().__init__(f'rate limit (${self.wait}s, captcha={self.captcha})')


# ----------------------------------------------------------------------
# Normalizacion de fills -> formato identico al de rithmic_import
# ----------------------------------------------------------------------
def tradovate_fills_to_uniform(fills, contracts_map):
    """Tradovate pour -> {symbol, side, qty, price, time(datetime), account_id}."""
    out = []
    for f in fills:
        try:
            from datetime import datetime
            raw = f.get('actionDate') or ''
            # Tradovate ISO: '2026-11-09T14:02:31.123Z'
            dt = datetime.fromisoformat(raw.replace('Z', '+00:00')) if raw else None
            if dt is not None:
                dt = dt.replace(tzinfo=None)     # naive, como el resto del journal
            contract_id = f.get('contractId')
            cinfo = contracts_map.get(contract_id, {})
            qty = int(f.get('qty') or 0)
            price = float(f.get('price') or 0)
            side = 'Buy' if str(f.get('buySell') or 'Buy').lower().startswith('b') else 'Sell'
            if not (qty and price and dt):
                continue
            out.append({
                'symbol': cinfo.get('symbol') or (cinfo.get('name') or 'N/A').split()[0].upper(),
                'side': 'B' if side == 'Buy' else 'S',
                'qty': qty,
                'price': price,
                'time': dt,
                'account_id': f.get('accountId'),
                'fill_id': f.get('id'),
                'commission': f.get('commissionCharge') or f.get('commission'),
            })
        except Exception:
            continue
    out.sort(key=lambda x: (x['time'] or 0, x.get('fill_id') or 0))
    return out


def cred_b64(name, password):
    return _b64(name), _b64(password)


def cred_unwrap(conn):
    return _unb64(getattr(conn, 'username_b64', '')), _unb64(getattr(conn, 'password_b64', ''))
