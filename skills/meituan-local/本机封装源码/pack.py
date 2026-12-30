"""Build from the published archive and the pinned, isolated Python dependencies."""
import base64
import hashlib
import io
from pathlib import Path
import zipfile
import sys
import json

def sha(p):
    return hashlib.sha256(p).hexdigest()

root=Path(__file__).resolve().parent
interpreter=Path(sys.executable).absolute()
zip_path=root/'meituan-coupon.zip'
if sha(zip_path.read_bytes())!='92adf268feb706c464e1de82808f6ea00b9df7cfd8ca857c432f78b8aa3e014c':
    raise SystemExit('unknown archive')
store=io.BytesIO()
def add(z,name,data):
    m=zipfile.ZipInfo(name,date_time=(2026,4,13,0,0,0))
    m.compress_type=zipfile.ZIP_DEFLATED
    m.external_attr=0o600<<16
    z.writestr(m,data)
with zipfile.ZipFile(store,'w') as z,zipfile.ZipFile(zip_path) as source:
    for i in ['auth.py','issue.py','query.py','common.py','config.json','skill_cache_cli.py']:
        add(z,'provider/'+i,source.read('meituan-coupon/scripts/'+i))
    for i in ['transport.py','receipt.py','bridge.py']:
        add(z,i,(root/i).read_bytes())
    for p in sorted((root/'deps').rglob('*')):
        if p.is_file() and not p.is_symlink() and '__pycache__' not in p.parts and p.suffix not in ('.pyc','.pyo') and p.name!='.lock' and p.parent.name!='bin':
            add(z,p.relative_to(root).as_posix(),p.read_bytes())
blob=store.getvalue()
if sys.argv[1:] == ['--windows']:
    (root/'tools.zip').write_bytes(blob)
    (root/'runtime.json').write_text(json.dumps({
        "Python": str(interpreter), "PythonDigest": sha(interpreter.read_bytes()),
        "ArchiveDigest": sha(blob)
    }), encoding='utf-8')
    sys.exit(0)
text='let archiveDigest="'+sha(blob)+'"\nlet pythonDigest="'+sha(interpreter.read_bytes())+'"\nlet embeddedPayload="""\n'+base64.encodebytes(blob).decode()+'"""\n'
if not str(interpreter).isascii() or any(ord(c)<32 for c in str(interpreter)):
    raise SystemExit('Please choose a Python executable with an ASCII path')
text='let buildInterpreter='+json.dumps(str(interpreter))+'\n'+text
(root/'Embedded.swift').write_text(text)
print("embedded bytes",len(blob))
