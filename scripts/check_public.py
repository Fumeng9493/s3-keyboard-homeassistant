"""Fail closed on private files; run before any public release."""
from pathlib import Path
import subprocess,re,json,ast,hashlib
ROOT=Path(__file__).resolve().parents[1]
def check(paths):
 errors=[]
 for relative in paths:
  p=ROOT/relative
  allowed=relative in {'.gitignore','README.md','SHA256SUMS.txt','hacs.json','SOURCE_POLICY.md'} or relative.startswith(('custom_components/c5_keyboard/','tests/','scripts/','.github/workflows/'))
  if not allowed or p.suffix.lower() in {'.bin','.elf','.zip','.ttf','.pem','.key','.log','.pyc'} or any(x in p.parts for x in ('__pycache__','.storage','models','production','gerber','pcb')):
   errors.append(relative+': outside public source scope');continue
  if relative=='custom_components/c5_keyboard/brand/icon.png':
   if hashlib.sha256(p.read_bytes()).hexdigest()!='48c8beb7cb3e95b315a1c952ae8c841aac7639dce42e240e824e601ad7f92dbf':
    errors.append(relative+': unreviewed icon')
   continue
  raw=p.read_text(encoding='utf8')
  if re.search(r'github_pat_[A-Za-z0-9_]{20,}|gh[pousr]_[A-Za-z0-9]{20,}|eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+|-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----',raw):errors.append(relative+': possible credential')
  if p.suffix=='.py':ast.parse(raw,filename=relative)
  if p.suffix=='.json':json.loads(raw)
 if errors:raise SystemExit('\n'.join(errors))
 return len(paths)
if __name__=='__main__':
 paths=subprocess.check_output(['git','ls-files','--cached','--others','--exclude-standard'],cwd=ROOT,text=True).splitlines()
 print('PASS public source scope, credential patterns and syntax:',check(sorted(set(paths))),'files')
