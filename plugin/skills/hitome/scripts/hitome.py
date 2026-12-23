#!/usr/bin/env python3
"""セッションの経緯の図を作り、ブラウザで開く。引数: セッション ID。HITOME_NO_OPEN=1 なら開かない。
extract.py(記録から出来事を取り出す)→ write_data.py(claude が図のデータを書く)→ check.py(検査)→ build.py(page.html へ埋め込む)の順に進む。
同じセッションでは同じファイルを更新する。前回から出来事が増えていなければ、claude を呼ばずに前回の図を開く。"""
import json,os,shutil,subprocess,sys,tempfile,time
D=os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0,D)
from build import model,page
from extract import OUT,extract
def key(ev): return [[e['kind'],e['text'],None if e['kind']=='今の状態' else e['t']] for e in ev['events']]
def read(p):
    try: return json.load(open(p))
    except (OSError,ValueError): return None
def main(sid):
    t=time.time(); os.makedirs(OUT,mode=0o700,exist_ok=True); O=os.path.join(OUT,sid); ev=extract(sid)
    if not ev or not any(e['kind']=='発言' for e in ev['events']): sys.exit('このセッションには、図にする発言がまだ無い')
    old,data=read(O+'/events.json'),read(O+'/data.json'); same=bool(old and data and key(old)==key(ev))
    with tempfile.TemporaryDirectory() as T: # 途中で失敗しても前回の図を残すため、できてから置き換える
        json.dump(ev,open(T+'/events.json','w'),ensure_ascii=False,indent=1)
        if same: json.dump(data,open(T+'/data.json','w'),ensure_ascii=False,indent=1)
        else:
            r=subprocess.run([sys.executable,D+'/write_data.py',T+'/events.json',T+'/data.json']+([O+'/events.json',O+'/data.json'] if old and data else []),capture_output=True,text=True)
            if r.returncode: sys.exit('図のデータを作れなかった。\n'+(r.stdout+r.stderr)[-1500:])
        page([model(read(T+'/data.json'),ev)],T); os.makedirs(O,mode=0o700,exist_ok=True)
        for f in('events.json','data.json','index.html'): shutil.move(T+'/'+f,O+'/'+f)
    app=shutil.which('open' if sys.platform=='darwin' else 'xdg-open'); show=bool(app and not os.environ.get('HITOME_NO_OPEN'))
    if show: subprocess.run([app,O+'/index.html'])
    print(('前回から変わっていないので、前回の図を' if same else '図を')+('開いた' if show else '使う' if same else '作った')+f'({time.time()-t:.0f}秒): {O}/index.html')
if __name__=='__main__':
    if len(sys.argv)!=2 or len(sys.argv[1])<8: sys.exit('引数: セッション ID')
    main(sys.argv[1])
