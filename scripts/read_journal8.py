import zipfile
import sys

zip_path = r'C:\Users\yoelz\Downloads\journal.zip'

# First, list files without reading content
with zipfile.ZipFile(zip_path, 'r') as zf:
    files = zf.namelist()
    
# Write header to stdout
sys.stdout.buffer.write(b"Files in journal.zip:\n")
for name in files:
    # Use bytes directly - name is already str from namelist()
    name_bytes = name.encode('utf-8', errors='replace')
    sys.stdout.buffer.write(b"  ")
    sys.stdout.buffer.write(name_bytes)
    sys.stdout.buffer.write(b"\n")

# Now read each file individually
for name in files:
    try:
        with zipfile.ZipFile(zip_path, 'r') as zf:
            content = zf.read(name)
            # Try to decode with different encodings
            for encoding in ['utf-8', 'cp1252', 'latin-1']:
                try:
                    decoded = content.decode(encoding, errors='ignore')
                    name_bytes = name.encode('utf-8', errors='replace')
                    sys.stdout.buffer.write(b"\n=== Content of ")
                    sys.stdout.buffer.write(name_bytes)
                    sys.stdout.buffer.write(b" ===\n")
                    sys.stdout.buffer.write(decoded[:3000].encode('utf-8', errors='ignore'))
                    break
                except:
                    continue
    except Exception as e:
        name_bytes = name.encode('utf-8', errors='replace')
        error_msg = "Error reading " + name_bytes + ": " + str(e).encode('utf-8', errors='replace')
        sys.stdout.buffer.write(error_msg + b"\n")
