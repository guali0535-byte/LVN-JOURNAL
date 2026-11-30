# Trading Journal - AGENTS.md

This file contains essential guidance for OpenCode agents working in the trading journal repository. It answers: "Would an agent likely miss this without help?"

## Architecture Overview

- **Type**: Flask web application with SQLite database
- **Location**: `trading_journal/` directory
- **Main Entry Point**: `trading_journal/app.py` (Flask app)
- **Database**: `trading_journal.db` (SQLite, same directory as app.py)

## Key Files & Purpose

| File | Purpose |
|------|---------|
| `trading_journal/app.py` | Main Flask application with Trade model and API endpoints |
| `trading_journal/models.py` | SQLAlchemy Base class (not used directly by app.py) |
| `trading_journal/convert_csv.py` | Converts existing CSV journals to database format |
| `check_db.py` | Utility to inspect SQLite database contents |
| `run.bat` | Batch file to start the Flask app |
| `analyze_csv.py` | Analyzes CSV journal structure |

## Database Schema (trades table)

```sql
CREATE TABLE trades (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date DATETIME NOT NULL,           -- ISO format: "2026-08-17T21:00:00"
    pair VARCHAR(50) NOT NULL,        -- e.g., "MNQ", "EURUSD"
    type_ VARCHAR(20) NOT NULL,       -- "LONG" or "SHORT"
    entry_price NUMERIC(10, 4) NOT NULL,
    exit_price NUMERIC(10, 4),
    volume INTEGER,
    stop_loss NUMERIC(10, 4),
    take_profit NUMERIC(10, 4),
    pnl NUMERIC(10, 2) NOT NULL,      -- P&L in dollars
    commission FLOAT,
    slippage FLOAT,
    reason TEXT,
    notes TEXT,
    screenshot_url VARCHAR(500),
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
);
```

## CSV Journal Structure (Source Format)

The existing journal CSVs have these columns:

| Column | Description | Example Values |
|--------|-------------|----------------|
| Result | Trade outcome | "WIN??", "LOSS??" |
| Date | Trade date (Spanish format) | "17 de agosto de 2026" |
| Instrumento | Trading instrument | "MNQ", "EURUSD" |
| Session | Trading session | "ASIA", "NEW YORK" |
| Direction | Trade direction | "LONG", "SHORT" |
| PnL$ | Profit/Loss in dollars | -253, 472, 352 |

**Important**: The CSV date format is Spanish ("17 de agosto de 2026"), not ISO. The app expects ISO format (`%Y-%m-%d` or full datetime).

## How to Run

- Doble click en `run.bat` → arranca GexJournal y abre `http://127.0.0.1:5000` en el navegador.

### Start the Flask App
```bash
python trading_journal/app.py
# Or use the batch file:
run.bat
```

The app runs on `http://localhost:5000/` by default.

### Import Existing CSVs
```bash
python trading_journal/convert_csv.py
```

This script reads CSV journal files from:
- `C:\Users\yoelz\Downloads\GexJournal\Sin título 294ea703d817838faeb6019a69142dd0.csv`
- `C:\Users\yoelz\Downloads\GexJournal\Trade 23aea703d81783f8b77281c5cb109e05_all.csv`
- Other `.csv` files in the root

### Check Database Contents
```bash
python check_db.py
```

## API Endpoints

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/api/trades` | GET | Get all trades from database |
| `/api/trades/add` | POST | Add a new trade (JSON body required) |
| `/api/trades/import-csv` | POST | Upload CSV file to import |

## Integration Goals (Future Work)

1. **Rithmic/Lucid API**: Connect to Rithmic terminal's API to automatically sync trades
2. **Automatic Import**: Parse Rithmic CSV exports and import into database
3. **Dashboard UI**: Visual trading statistics display (win rate, P&L, etc.)

## Common Pitfalls

### Date Format Mismatch
- CSV dates: `"17 de agosto de 2026"` (Spanish)
- App expects: `datetime.strptime(row['date'], '%Y-%m-%d')` or ISO format
- **Fix**: The convert script must parse Spanish dates correctly

### Duplicate Detection
The import logic checks for duplicates by `(date, pair)` combination. Avoid running the converter twice without updating deduplication logic.

### Missing Dependencies
Ensure `requirements.txt` exists in `trading_journal/`. Minimum requirements:
- Flask ≥ 2.0
- SQLAlchemy ≥ 1.4
- pandas (for CSV conversion)
- requests (for Rithmic API integration)

## Testing Checklist

- [ ] Run `python check_db.py` to verify database structure
- [ ] Run `python trading_journal/convert_csv.py` to import test data
- [ ] Start Flask app: `python trading_journal/app.py`
- [ ] Visit `http://localhost:5000/api/trades` to verify API returns data
- [ ] Verify trade count matches expected number of CSV rows

## Development Workflow

1. **Analyze CSV**: Use `analyze_csv.py` to understand journal format
2. **Convert Data**: Run `convert_csv.py` to populate database
3. **Verify**: Check `check_db.py` for correct structure
4. **Test App**: Start Flask and verify endpoints work
5. **Debug**: If issues arise, check the CSV → mapping logic in `convert_csv.py`

## Next Steps (Based on Context)

1. Fix/verify `convert_csv.py` to correctly map Spanish date format to ISO
2. Test import with existing CSV files
3. Verify data appears in Flask app and API endpoints
4. Implement Rithmic/Lucid API integration for automatic trade sync
