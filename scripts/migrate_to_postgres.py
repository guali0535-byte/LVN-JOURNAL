"""
Migra los datos de la base SQLite local (trading_journal.db) a Postgres.

Uso:
    set DATABASE_URL=postgresql://user:pass@host:5432/dbname
    python scripts/migrate_to_postgres.py

Requiere: psycopg2-binary instalado (pip install psycopg2-binary)
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'trading_journal'))

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app import Base, Account, Payout, OrderEntry, JournalEntry, Playbook, PremarketPlan
from app import BrokerConnection, AppSetting, CustomList, Trade

SQLITE_PATH = ROOT / 'trading_journal.db'
DATABASE_URL = os.environ.get('DATABASE_URL')

if not DATABASE_URL:
    print("ERROR: define la variable de entorno DATABASE_URL con la cadena de Postgres.")
    sys.exit(1)
if DATABASE_URL.startswith('postgres://'):
    DATABASE_URL = DATABASE_URL.replace('postgres://', 'postgresql+psycopg2://', 1)
elif DATABASE_URL.startswith('postgresql://'):
    DATABASE_URL = DATABASE_URL.replace('postgresql://', 'postgresql+psycopg2://', 1)

print(f"Origen (SQLite): {SQLITE_PATH}")
print(f"Destino (Postgres): {DATABASE_URL.split('@')[-1]}")

src_engine = create_engine(f'sqlite:///{SQLITE_PATH}', future=True)
dst_engine = create_engine(DATABASE_URL, future=True, pool_pre_ping=True)

# Crear tablas en Postgres
Base.metadata.create_all(dst_engine)

SrcSession = sessionmaker(bind=src_engine, future=True)
DstSession = sessionmaker(bind=dst_engine, future=True)

models = [Account, Payout, OrderEntry, JournalEntry, Playbook, PremarketPlan,
          BrokerConnection, AppSetting, CustomList, Trade]

src = SrcSession()
dst = DstSession()

for Model in models:
    rows = src.query(Model).all()
    if not rows:
        print(f"  {Model.__tablename__}: 0 filas (vacio)")
        continue
    # Evitar duplicados si se corre dos veces
    existing_ids = {r[0] for r in dst.query(Model.id).all()} if hasattr(Model, 'id') else set()
    added = 0
    for row in rows:
        if hasattr(Model, 'id') and row.id in existing_ids:
            continue
        # Copiar atributos (excluyendo _sa_instance_state)
        data = {k: v for k, v in row.__dict__.items() if not k.startswith('_')}
        dst.add(Model(**data))
        added += 1
    dst.commit()
    print(f"  {Model.__tablename__}: {added} filas migradas ({len(rows)} en origen)")

# Reiniciar secuencias (autoincrement) en Postgres para evitar PK duplicados
from sqlalchemy import text
with dst_engine.connect() as conn:
    for Model in models:
        tbl = Model.__tablename__
        try:
            conn.execute(text(
                f"SELECT setval(pg_get_serial_sequence('{tbl}', 'id'), "
                f"COALESCE((SELECT MAX(id) FROM {tbl}), 1))"
            ))
        except Exception:
            pass
    conn.commit()

src.close()
dst.close()
print("\nMigracion completada. Verifica en Postgres y configura DATABASE_URL en Vercel.")