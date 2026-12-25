"""Build integration-only ZIP; optionally publish a GitHub release in Actions."""
from pathlib import Path
import os,json,hashlib,zipfile,urllib.request,urllib.error
ROOT=Path(__file__).resolve().parents[1]
from check_public import check
base=ROOT/'custom_components/c5_keyboard'
paths=[p.relative_to(ROOT).as_posix() for p in base.rglob('*') if p.is_file() and '__pycache__' not in p.parts and (p.suffix!='.js' or p.name in (base/'panel.py').read_text(encoding='utf8'))]
check(paths)
version=json.loads((base/'manifest.json').read_text())['version']
out=ROOT/'dist';out.mkdir(exist_ok=True)
payload={n:(ROOT/n).read_bytes() for n in paths}
payload['SHA256SUMS.txt']=''.join(hashlib.sha256(v).hexdigest()+'  '+n+'\n' for n,v in sorted(payload.items())).encode()
archive=out/f'DialtaroKeyX1_HA_{version}_INSTALL.zip'
with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as z:
 for n,v in payload.items():z.writestr(n,v)
with zipfile.ZipFile(archive) as z:
 assert z.testzip() is None
 for n,v in payload.items():assert hashlib.sha256(z.read(n)).digest()==hashlib.sha256(v).digest()
print('Verified integration-only release:',archive.name)
if os.environ.get('PUBLISH_RELEASE')=='1':
 token=os.environ['GITHUB_TOKEN'];repo=os.environ['GITHUB_REPOSITORY'];api='https://api.github.com/repos/'+repo
 def request(url,data=None,method='GET',content_type='application/json'):
  req=urllib.request.Request(url,data=data,method=method,headers={'Authorization':'Bearer '+token,'Accept':'application/vnd.github+json','Content-Type':content_type,'X-GitHub-Api-Version':'2022-11-28'})
  with urllib.request.urlopen(req) as response:return json.load(response)
 try:release=request(api+'/releases/tags/'+version)
 except urllib.error.HTTPError as error:
  if error.code!=404:raise
  release=request(api+'/releases',json.dumps({'tag_name':version,'target_commitish':os.environ['GITHUB_SHA'],'name':'DialtaroKeyX1 '+version,'body':'设备筛选随当前键盘和按键保存，基本设置、标签配置和反馈检查共用同一选择。主动选择「全部设备」也会记住。筛选仅限制候选项，已有标签的绑定不会自动更换。更换组合设备类型时先配置新标签，保存通过后才替换原设备。修复返回时带出旧标准实体和不同组合类型沿用旧指令的问题。更新后请重启 Home Assistant 并刷新侧栏页面，无需更新固件或上位机。','draft':False,'prerelease':False}).encode(),'POST')
 if not any(a['name']==archive.name for a in release.get('assets',[])):
  request(release['upload_url'].split('{')[0]+'?name='+archive.name,archive.read_bytes(),'POST','application/zip')
 print('Published:',release['html_url'])
