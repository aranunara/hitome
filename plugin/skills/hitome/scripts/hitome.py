#!/usr/bin/env python3
"""セッションの経緯の図を作り、ブラウザで開く。引数: セッション ID。HITOME_NO_OPEN=1 なら開かない。
--hook のときは、フックの入力(JSON)からセッション ID を読み、結果をフックの出力で返す。/hitome がモデルに渡る前に止めるので、長い会話を読み直す時間と費用がかからない。
extract.py(記録から出来事を取り出す)→ write_data.py(claude が図のデータを書く。check.py が検査する)→ build.py(page.html へ埋め込む)の順に進む。
同じセッションでは同じファイルを更新する。前回から、途中の報告と時刻のほかに変わったものが無ければ、claude に尋ねずに更新する。"""
import json,os,re,shutil,subprocess,sys,tempfile,time
D=os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0,D)
from build import model,page
from check import check,mend,soft
from extract import OUT,extract
from write_data import Claude,Failed,carry,write
def key(ev): return [[e['kind'],re.sub('最後の記録は.*','',e['text'])] if e['kind']=='今の状態' else [e['kind'],e['text'],e['t']] for e in ev['events'] if e['kind']!='途中の報告']
def read(p):
    try: return json.load(open(p))
    except (OSError,ValueError): return None
def main(sid):
    t=time.time(); os.makedirs(OUT,mode=0o700,exist_ok=True); O=os.path.join(OUT,sid); ai=None
    try: ai=Claude() # 起動に1秒ほどかかるので、記録を読む前に始めておく
    except (Failed,OSError): pass
    try:
        ev=extract(sid)
        if not ev or not any(e['kind']=='発言' for e in ev['events']): raise Failed('このセッションには、図にする発言がまだ無い')
        old,data=read(O+'/events.json'),read(O+'/data.json')
        if not(old and data and 'refs' in old and '章' not in data): old=data=None # 前の版のデータは引き継がない
        same=False
        if old and key(old)==key(ev): d=mend(carry(old,data,ev),ev); same=all(map(soft,check(d,ev)))
        if same: data=d
        else:
            try: data,log=write(ev,(old,data) if old else None,ai)
            except Failed:
                if not old: raise
                data,log=write(ev) # 前回の図から直せなかったときは、初めから書かせる
            if os.environ.get('HITOME_DEBUG'): print(*log,sep='\n',file=sys.stderr)
    finally:
        if ai: ai.close()
    with tempfile.TemporaryDirectory() as T: # 途中で失敗しても前回の図を残すため、できてから置き換える
        for f,x in(('events.json',ev),('data.json',data)): json.dump(x,open(f'{T}/{f}','w'),ensure_ascii=False,indent=1)
        page([model(data,ev)],T); os.makedirs(O,mode=0o700,exist_ok=True)
        for f in('events.json','data.json','index.html'): shutil.move(f'{T}/{f}',f'{O}/{f}')
    app=shutil.which('open' if sys.platform=='darwin' else 'xdg-open'); show=bool(app and not os.environ.get('HITOME_NO_OPEN'))
    if show: subprocess.run([app,O+'/index.html'])
    return ('前回から変わっていないので、前回の図を' if same else '図を')+('開いた' if show else '使う' if same else '作った')+f'({time.time()-t:.0f}秒): {O}/index.html'
def hook():
    d=json.load(sys.stdin)
    if d.get('command_name') not in('hitome','hitome:hitome'): return
    try:
        if not os.path.exists(d.get('transcript_path') or ''): raise Failed('このセッションには、図にする発言がまだ無い') # 最初の発言より前は、記録のファイルが無い
        s=main(d['session_id'])
    except (Failed,SystemExit) as x: s=f'図を作れなかった。{x}'
    except Exception as x: s=f'図を作れなかった。{type(x).__name__}: {x}'
    print(json.dumps(dict(decision='block',reason=s),ensure_ascii=False))
if __name__=='__main__':
    if '--hook' in sys.argv: hook()
    else:
        try: print(main(sys.argv[1]))
        except Failed as x: sys.exit(f'図を作れなかった。{x}')
