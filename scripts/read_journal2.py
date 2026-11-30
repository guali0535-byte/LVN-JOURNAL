import zipfile
import sys

zip_path = r'C:\Users\yoelz\Downloads\journal.zip'

with open(zip_path, 'rb') as f:
    with zipfile.ZipFile(f, 'r') as zf:
        files = zf.namelist()
        
print("Files in journal.zip:")
for name in files:
    # Use repr to handle special characters safely
    name_display = repr(name)[1:-1]  # Remove quotes
    print("  " + name_display)
    
    # Read content
    try:
        content = zf.read(name)
        # Try to decode with different encodings
        for encoding in ['utf-8', 'cp1252', 'latin-1']:
            try:
                decoded = content.decode(encoding, errors='ignore')
                print("\n=== Content of " + name_display + " ===")
                print(decoded[:3000])  # First 3000 chars
                break
            except:
                continue
    except Exception as e:
        print("Error reading " + name_display + ": " + str(e))
