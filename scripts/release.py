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
  release=request(api+'/releases',json.dumps({'tag_name':version,'target_commitish':os.environ['GITHUB_SHA'],'name':'DialtaroKeyX1 '+version,'body':'新增 12 类设备模板，电视有 21 项可选，支持独立配置频道、选集、导航和单键电源切换。标准和组合设备均可增删、排序自定义标签，单独选择动作和反馈来源。按钮按 HA 设备注册表在同一设备内唯一匹配。每个按键最多 8 项，组合空调预留 4 项，组合灯光预留 3 项。更新后重启 Home Assistant 并刷新侧栏，无需迁移旧配置或重刷固件。本版使用模拟实体测试，尚未实机联调。','draft':False,'prerelease':False}).encode(),'POST')
 if not any(a['name']==archive.name for a in release.get('assets',[])):
  request(release['upload_url'].split('{')[0]+'?name='+archive.name,archive.read_bytes(),'POST','application/zip')
 print('Published:',release['html_url'])
