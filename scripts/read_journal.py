import zipfile

zip_path = r'C:\Users\yoelz\Downloads\journal.zip'

with open(zip_path, 'rb') as f:
    with zipfile.ZipFile(f, 'r') as zf:
        files = zf.namelist()
        
print("Files in journal.zip:")
for name in files:
    print(f"  {name}")
    
    # Read content
    try:
        content = zf.read(name)
        # Try to decode with different encodings
        for encoding in ['utf-8', 'cp1252', 'latin-1']:
            try:
                decoded = content.decode(encoding, errors='ignore')
                print(f"\n=== Content of {name} ===")
                print(decoded[:3000])  # First 3000 chars
                break
            except:
                continue
    except Exception as e:
        print(f"Error reading {name}: {e}")
