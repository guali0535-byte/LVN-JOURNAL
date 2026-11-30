import zipfile
import os

zip_path = r'C:\Users\yoelz\Downloads\journal.zip'
output_dir = r'C:\Users\yoelz\Downloads\GexJournal'

# Create output directory if it doesn't exist
os.makedirs(output_dir, exist_ok=True)

with open(zip_path, 'rb') as f:
    with zipfile.ZipFile(f, 'r') as zf:
        files = zf.namelist()
        
print("Files in journal.zip:")
for name in files:
    print(f"  {name}")
    
    # Read content
    try:
        content = zf.read(name).decode('utf-8', errors='ignore')
        with open(os.path.join(output_dir, name.replace('/', os.sep)), 'w', encoding='utf-8') as out:
            out.write(content)
        print(f"  Extracted {name} to {output_dir}")
    except Exception as e:
        print(f"  Error reading {name}: {e}")
