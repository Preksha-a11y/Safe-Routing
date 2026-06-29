"""
rename_to_crisp.py
Bulk renames 'Vigilant Minds' → 'CRISP' and 'V2.7b' → 'v1.0'
across all .py, .md, .txt, .json files in the project.

CRISP = Crime-Risk Integrated Safe Pathfinding
"""
import os, sys
sys.stdout.reconfigure(encoding='utf-8')

ROOT = os.path.dirname(os.path.abspath(__file__))

REPLACEMENTS = [
    # Exact case variants
    ('Vigilant Minds V2.7b',  'CRISP v1.0'),
    ('Vigilant Minds v2.7b',  'CRISP v1.0'),
    ('VigilantMinds_V2.7b',   'CRISP_v1.0'),
    ('VigilantMinds V2.7b',   'CRISP v1.0'),
    ('Vigilant Minds',        'CRISP'),
    ('VigilantMinds',         'CRISP'),
    ('vigilant minds',        'CRISP'),
    ('vigilant_minds',        'crisp'),
    # Version tag
    ('V2.7b',                 'v1.0'),
    ('v2.7b',                 'v1.0'),
]

SKIP_DIRS  = {'__pycache__', '.git', 'node_modules', 'figures', 'data',
              '.tempmediaStorage', 'idea'}
SKIP_FILES = {'rename_to_crisp.py'}
EXTENSIONS = {'.py', '.md', '.txt', '.json'}

updated = []
skipped = []

for dirpath, dirs, files in os.walk(ROOT):
    dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
    for fname in files:
        if fname in SKIP_FILES:
            continue
        _, ext = os.path.splitext(fname)
        if ext not in EXTENSIONS:
            continue
        fpath = os.path.join(dirpath, fname)
        try:
            with open(fpath, encoding='utf-8', errors='ignore') as f:
                original = f.read()
            modified = original
            for old, new in REPLACEMENTS:
                modified = modified.replace(old, new)
            if modified != original:
                with open(fpath, 'w', encoding='utf-8') as f:
                    f.write(modified)
                rel = os.path.relpath(fpath, ROOT)
                updated.append(rel)
        except Exception as e:
            skipped.append((fname, str(e)))

print(f'Updated {len(updated)} files:')
for f in sorted(updated):
    print(f'  ✓  {f}')

if skipped:
    print(f'\nSkipped {len(skipped)} files (errors):')
    for f, e in skipped:
        print(f'  ✗  {f}: {e}')

# Also rename the output docx name in build_ieee_clean.py
build_path = os.path.join(ROOT, 'build_ieee_clean.py')
if os.path.exists(build_path):
    with open(build_path, encoding='utf-8') as f:
        content = f.read()
    content = content.replace(
        'VigilantMinds_IEEE_Access_Paper.docx',
        'CRISP_IEEE_Access_Paper.docx'
    )
    with open(build_path, 'w', encoding='utf-8') as f:
        f.write(content)
    print('\nAlso renamed output docx → CRISP_IEEE_Access_Paper.docx')

print('\nDone. Run: python build_ieee_clean.py to rebuild the paper.')
