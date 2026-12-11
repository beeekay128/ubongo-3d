from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
import json,random,secrets,time,threading,itertools,sys,re
ROOT=Path(__file__).resolve().parent
BANK=json.loads((ROOT/'ubongo_bank.json').read_text()); CAT={p['id']:p for p in json.loads((ROOT/'ubongo_catalog.json').read_text())}
PUZZLES={p['id']:p for ps in BANK.values() for p in ps}
ROOMS={}; LOCK=threading.RLock()
def norm(c):
 m=[min(v[i] for v in c) for i in range(3)];return tuple(sorted(tuple(v[i]-m[i] for i in range(3)) for v in c))
ROT={id:{norm([tuple(v[p[i]]*s[i] for i in range(3)) for v in b['cells']]) for p in itertools.permutations(range(3)) for s in itertools.product([-1,1],repeat=3) if (-1)**sum(p[i]>p[j] for i in range(3) for j in range(i+1,3))*s[0]*s[1]*s[2]==1} for id,b in CAT.items()}
def valid(p,blocks):
 if not isinstance(blocks,list) or len(blocks)!=len(p['ids']):return False
 try:
  if sorted(b['id'] for b in blocks)!=sorted(p['ids']):return False
  occ=set();target={(x,y,z) for x,y in p['floor'] for z in range(2)}
  for b in blocks:
   c=b['cells'];pos=b['pos']
   if len(c)!=len(CAT[b['id']]['cells']) or len(pos)!=3 or any(type(x)!=int or abs(x)>100 for v in [pos]+c for x in v) or any(len(v)!=3 for v in c):return False
   if norm(c) not in ROT[b['id']]:return False
   for v in c:
    w=tuple(v[i]+pos[i] for i in range(3))
    if w not in target or w in occ:return False
    occ.add(w)
  return occ==target
 except (KeyError,TypeError,ValueError,IndexError):return False
def newround(r):
 r['round']+=1;r['rank']=[];r['deadline']=None;r['nextAt']=None;r['phase']='play'
 count=3 if r['mode']=='series' else 1
 ids=[p['id'] for p in BANK[str(r['level'])] if p['id'] not in r['used']]
 if len(ids)<count:r['used']=[];ids=[p['id'] for p in BANK[str(r['level'])]]
 r['boards']=random.sample(ids,count);r['used']+=r['boards']
 for p in r['players']:p['done']=0

def finish(r):
 top=max(p['score'] for p in r['players']);r['deadline']=None
 if r['mode']=='series' or top>=r['goal']:
  r['phase']='finished';r['winners']=[p['name'] for p in r['players'] if p['score']==top]
 else:r['phase']='between';r['nextAt']=time.time()+3

def tick(r):
 if r['phase']=='play' and r['deadline'] and time.time()>=r['deadline']:finish(r)
 if r['phase']=='between' and time.time()>=r['nextAt']:newround(r)
def state(r,token):
 tick(r)
 return {k:r[k] for k in ['code','capacity','mode','level','goal','grace','phase','round','boards','rank','deadline','nextAt','winners']}|{'players':[{k:p[k] for k in ['name','score','done','id']} for p in r['players']], 'you':next(p['id'] for p in r['players'] if p['token']==token),'host':r['players'][0]['token']==token,'now':time.time()}
def handle(a):
 op=a.get('op');now=time.time()
 for c in list(ROOMS):
  if now-ROOMS[c]['touched']>21600:del ROOMS[c]
 if op=='create':
  capacity=int(a.get('capacity',2));level=int(a.get('level',1));goal=int(a.get('goal',5));grace=int(a.get('grace',30));mode=a.get('mode')
  if capacity not in (2,3,4) or level not in range(1,6) or not 1<=goal<=30 or grace not in (15,30,60) or mode not in ('single','series'):raise ValueError('설정 오류')
  code=secrets.token_hex(3).upper()
  while code in ROOMS:code=secrets.token_hex(3).upper()
  ROOMS[code]=dict(code=code,capacity=capacity,mode=mode,level=level,goal=goal,grace=grace,phase='lobby',round=0,boards=[],rank=[],deadline=None,nextAt=None,winners=[],players=[],used=[],touched=now)
  a['code']=code;op='join'
 code=str(a.get('code','')).upper();r=ROOMS.get(code)
 if not r:raise ValueError('방을 찾을 수 없습니다.')
 r['touched']=now;tick(r)
 if op=='join':
  if r['phase']!='lobby' or len(r['players'])>=r['capacity']:raise ValueError('입장할 수 없는 방입니다.')
  name=str(a.get('name','')).strip()[:20] or 'Player'
  if any(p['name']==name for p in r['players']):raise ValueError('다른 이름을 사용하세요.')
  token=secrets.token_urlsafe(24);r['players'].append(dict(name=name,token=token,id=secrets.token_hex(5),score=0,done=0));return state(r,token)|{'token':token}
 token=a.get('token');p=next((p for p in r['players'] if p['token']==token),None)
 if not p:raise ValueError('참가 인증 오류')
 if op=='start':
  if p!=r['players'][0] or r['phase']!='lobby' or len(r['players'])!=r['capacity']:raise ValueError('모든 참가자가 입장해야 시작할 수 있습니다.')
  newround(r)
 elif op=='solve':
  if r['phase']!='play' or a.get('round')!=r['round']:return state(r,token)
  if p['done']>=len(r['boards']) or a.get('board')!=r['boards'][p['done']]:return state(r,token)
  if not valid(PUZZLES[a['board']],a.get('blocks')):raise ValueError('서버 정답 검증 실패')
  p['done']+=1
  if p['done']==len(r['boards']):
   r['rank'].append(p['id']);p['score']+=r['capacity']-len(r['rank'])
   if r['capacity']==2 or len(r['rank'])==r['capacity']:finish(r)
   elif len(r['rank'])==r['capacity']-1:r['deadline']=time.time()+r['grace']
 elif op!='state':raise ValueError('지원하지 않는 요청')
 return state(r,token)
class Handler(BaseHTTPRequestHandler):
 def do_GET(self):
  if self.path.split('?')[0] not in ('/','/index.html'):self.send_error(404);return
  public={k:[{a:b for a,b in p.items() if a!='solution'} for p in ps] for k,ps in BANK.items()};html=(ROOT/'index.html').read_text();b=re.sub(r'/\*BANK_START\*/.*?/\*BANK_END\*/',lambda _:json.dumps(public,separators=(',',':')),html,flags=re.S).encode();self.send_response(200);self.send_header('Content-Type','text/html; charset=utf-8');self.send_header('Content-Length',str(len(b)));self.end_headers();self.wfile.write(b)
 def do_POST(self):
  if self.path!='/api':self.send_error(404);return
  try:
   n=int(self.headers.get('Content-Length',0))
   if n>32000 or n<1:raise ValueError('요청 크기 오류')
   a=json.loads(self.rfile.read(n))
   with LOCK:result=handle(a)
   status=200
  except (ValueError,TypeError,KeyError,AttributeError) as e:result={'error':str(e)};status=400
  b=json.dumps(result,ensure_ascii=False).encode();self.send_response(status);self.send_header('Content-Type','application/json; charset=utf-8');self.send_header('Cache-Control','no-store');self.send_header('Content-Length',str(len(b)));self.end_headers();self.wfile.write(b)
 def log_message(self,fmt,*args):pass
if __name__=='__main__':
 port=int(sys.argv[1]) if len(sys.argv)>1 else 8000
 print(f'우봉고 3D: http://localhost:{port}',flush=True);ThreadingHTTPServer(('0.0.0.0',port),Handler).serve_forever()
