"""
GexJournal — Importador del CSV del journal a la base de datos SQLite.
Lee los CSV exportados (formato Notion: Result, Date, Instrumento, Session,
Direction, Setup, RR, Time, PnL$, Why...) y los inserta sin duplicados.

Uso:  python trading_journal/convert_csv.py
"""

from pathlib import Path

from app import DB_PATH, import_journal_csv, Session
from app import Trade  # noqa: F401  (crea la tabla)


def main():
    base_dir = Path(__file__).resolve().parent.parent  # raiz del proyecto
    csv_files = sorted(set(base_dir.glob('*.csv')) | set(base_dir.glob('csv/*.csv')))

    if not csv_files:
        print('No se encontraron CSV en la raiz del proyecto.')
        return

    print(f'GexJournal — importando {len(csv_files)} CSV (DB: {DB_PATH})')
    total = 0
    for csv_file in csv_files:
        with open(csv_file, 'rb') as fh:
            result = import_journal_csv(fh, csv_file.name)
        total += result['imported']
        print(f"  {csv_file.name}: +{result['imported']} importados, "
              f"{result['skipped']} duplicados/omitidos, {result['failed']} con error")

    session = Session()
    count = session.query(Trade).count()
    session.close()
    print(f'Total insertado en esta corrida: {total} — trades en DB: {count}')


if __name__ == '__main__':
    main()
