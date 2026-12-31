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
  release=request(api+'/releases',json.dumps({'tag_name':version,'target_commitish':os.environ['GITHUB_SHA'],'name':'DialtaroKeyX1 '+version,'body':'DialtaroKeyX1 Home Assistant 正式版。支持按键映射、自定义标签、单击切换电源与设备反馈。\n\n下载 INSTALL.zip，解压后将 custom_components/c5_keyboard 放入 HA 配置目录的 custom_components 下。已有安装如未收到自动更新提示，请先备份并手动替换整个 c5_keyboard 文件夹，保留配置条目。重启 HA 并刷新浏览器，无需重新配对或刷写固件。','draft':False,'prerelease':False}).encode(),'POST')
 if not any(a['name']==archive.name for a in release.get('assets',[])):
  request(release['upload_url'].split('{')[0]+'?name='+archive.name,archive.read_bytes(),'POST','application/zip')
 print('Published:',release['html_url'])
