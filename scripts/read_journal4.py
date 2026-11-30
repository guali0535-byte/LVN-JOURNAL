import zipfile
import sys

zip_path = r'C:\Users\yoelz\Downloads\journal.zip'

with open(zip_path, 'rb') as f:
    with zipfile.ZipFile(f, 'r') as zf:
        files = zf.namelist()
        
sys.stdout.write("Files in journal.zip:\n")
for name in files:
    # Use bytes for display to avoid encoding issues
    name_bytes = name.encode('utf-8', errors='replace')
    sys.stdout.write("  " + name_bytes.decode('utf-8', errors='replace') + "\n")
    
    # Read content as bytes
    try:
        content = zf.read(name)
        # Try to decode with different encodings
        for encoding in ['utf-8', 'cp1252', 'latin-1']:
            try:
                decoded = content.decode(encoding, errors='ignore')
                sys.stdout.write("\n=== Content of " + name_bytes.decode('utf-8', errors='replace') + " ===\n")
                sys.stdout.write(decoded[:3000])  # First 3000 chars
                break
            except:
                continue
    except Exception as e:
        sys.stdout.write("Error reading " + name_bytes.decode('utf-8', errors='replace') + ": " + str(e) + "\n")
