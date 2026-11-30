import zipfile
import sys

zip_path = r'C:\Users\yoelz\Downloads\journal.zip'

with open(zip_path, 'rb') as f:
    with zipfile.ZipFile(f, 'r') as zf:
        files = zf.namelist()
        
# Write header to stdout
sys.stdout.buffer.write(b"Files in journal.zip:\n")
for name in files:
    # Use bytes directly - name is already str from namelist()
    name_bytes = name.encode('utf-8', errors='replace')
    sys.stdout.buffer.write(b"  ")
    sys.stdout.buffer.write(name_bytes)
    sys.stdout.buffer.write(b"\n")
    
    # Read content as bytes (zf still open here)
    try:
        content = zf.read(name)
        # Try to decode with different encodings
        for encoding in ['utf-8', 'cp1252', 'latin-1']:
            try:
                decoded = content.decode(encoding, errors='ignore')
                sys.stdout.buffer.write(b"\n=== Content of ")
                sys.stdout.buffer.write(name_bytes)
                sys.stdout.buffer.write(b" ===\n")
                sys.stdout.buffer.write(decoded[:3000].encode('utf-8', errors='ignore'))
                break
            except:
                continue
    except Exception as e:
        error_msg = "Error reading " + name_bytes + ": " + str(e).encode('utf-8', errors='replace')
        sys.stdout.buffer.write(error_msg + b"\n")
