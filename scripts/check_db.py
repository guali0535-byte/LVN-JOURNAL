import sqlite3

conn = sqlite3.connect('trading_journal.db')
cursor = conn.cursor()

# Verificar tabla y registros
cursor.execute("SELECT COUNT(*) FROM Trading")
count = cursor.fetchone()[0]
print(f"Registros en DB: {count}")

# Verificar estructura de la tabla
cursor.execute("PRAGMA table_info(Trading)")
columns = cursor.fetchall()
print("\nColumnas de la tabla Trading:")
for col in columns:
    print(f"  {col}")

conn.close()
