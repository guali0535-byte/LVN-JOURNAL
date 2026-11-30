import csv
with open(r'C:\Users\yoelz\Downloads\GexJournal\Sin título 294ea703d817838faeb6019a69142dd0.csv', 'r', encoding='utf-8') as f:
    reader = csv.reader(f)
    rows = list(reader)
    print(f"Total filas: {len(rows)}")
    print("\nCabeceras:")
    print(rows[0])
    print("\nPrimeras 5 filas de datos:")
    for i, row in enumerate(rows[1:6]):
        print(row)
