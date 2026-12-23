"""出来事の一覧と書式の説明だけを、文脈の無い claude -p に渡し、図のデータを書かせる。引数: events.json、出力 JSON、前回の events.json と data.json(あれば。前回と同じ名前を使わせる)。
ツールなし・設定なし・空のフォルダで起動する。違反があれば、違反を添えて2回まで書き直させる。"""
import json,os,shutil,subprocess,sys,tempfile,time
from check import check,doubt,load
D=os.path.dirname(os.path.abspath(__file__)); C=shutil.which('claude') or sys.exit('claude コマンドが PATH に無い'); EV=json.load(open(sys.argv[1]))
LIMIT=60000; good=None
def mid(s,a,b): return s if len(s)<=a+b+20 else s[:a]+' …(中略)… '+(s[-b:] if b else '')
def source(EV):
    """結論は返答の先頭、質問は末尾に多いので、長い本文は中間を省く。上限に収まるまで、途中の報告から順に縮める"""
    for k in(1,.8,.65,.52,.42,.34,.27,.21,.16,.12,.08):
        n={'発言':(1200*max(k,.25),500*max(k,.25)),'返答':(1000*k,600*k),'渡した先の返答':(500*k,250*k),'途中の報告':(400*k*k,0),'受信':(500*k,200*k),'渡す':(400*k,0),'今の状態':(800*max(k,.6),0)}
        L=[]
        for e in EV['events']:
            a,b=map(int,n.get(e['kind'],(300,0)))
            if e['kind']=='途中の報告' and a<40: continue
            L.append(f'■ {e["id"]} {e["t"][5:16].replace("T"," ")} {e["who"]} {e["kind"]}\n{mid(e["text"],a,b)}')
        s='\n\n'.join(L)
        if len(s)<=LIMIT: return s,k,len(L)
    return s,k,len(L)
ASK='\n\n■■ 尋ねた項目の一覧(このセッションか別のペインの AI が、人間に尋ねたか頼んだもの)\n'+'\n'.join(f'{q["id"]} {q["t"][5:16].replace("T"," ")} '+(next((p['name'] for p in EV['panes'] if p['n']==q['pane']),'') if q['pane'] else 'このセッション')+f': {q["text"]}' for q in EV['asks']) if EV.get('asks') else ''
def before(a,b):
    """前回の図の行と選択の名前。出来事が増えると ID がずれることがあるので、時刻と本文で今の ID に直す"""
    A=json.load(open(a)); P=json.load(open(b)); key=lambda e:(e['t'],e['kind'],e['text'][:80]); N={key(e):e['id'] for e in EV['events']}; M={e['id']:N.get(key(e)) for e in A['events']}; L=[]
    for r in P['行']:
        L.append(f'行「{r["名前"]}」: '+'、'.join(M[i] for i in r['発言'] if M.get(i))); L+=[f'  {o["種類"]} {M[o["id"]]}「{o["名前"]}」' for o in r.get('出来事') or [] if o.get('名前') and M.get(o.get('id'))]
    L+=[f'ほかに決めたこと {M[x["id"]]}「{x["名前"]}」' for x in P.get('ほかに決めたこと') or [] if M.get(x['id'])]
    return '\n\n■■ 前回の図の名前\n'+'\n'.join(L)
OLD=[a for a in sys.argv[3:] if a[:2]!='--']; ASK+=before(*OLD) if len(OLD)==2 else ''; LIMIT-=len(ASK); src,k,shown=source(EV); assert len(src)<=LIMIT; src+=ASK; print('入力',len(src),'字、縮小率',k,'出来事',shown,'/',len(EV['events']),'尋ねた項目',len(EV.get('asks') or []))
if '--dry' in sys.argv: sys.exit()
p=q='次の出来事の一覧から、図のデータを書いてください。\n「■」で始まる行が、出来事の ID、時刻、主体、種類で、その下が本文です。\n\n'+src; t0=time.time(); cost=0
for n in range(3):
    r=subprocess.run([C,'-p','--model','claude-opus-5-6','--effort','medium','--tools','','--setting-sources','','--strict-mcp-config','--disable-slash-commands','--no-session-persistence','--output-format','json','--system-prompt',open(D+'/format.md').read()],input=q,capture_output=True,text=True,cwd=tempfile.mkdtemp(),timeout=400)
    try: j=json.loads(r.stdout)
    except ValueError: sys.exit('claude を実行できなかった: '+(r.stderr or r.stdout)[-800:])
    if j.get('is_error'): sys.exit('claude がエラーを返した: '+str(j.get('result') or j.get('errors') or j.get('subtype'))[:800])
    cost+=j.get('total_cost_usd') or 0
    try: d=load(j['result']); e=check(d,EV)
    except ValueError as x: d=None; e=['JSON として読めない: '+str(x)]
    print(f'{n+1}回目 {time.time()-t0:.0f}秒',e or 'ok'); more=[]
    if not n and d:
        try: more=doubt(d,EV)
        except (AttributeError,KeyError,TypeError): pass
        if more: print('  見直し',more)
        if not e: good=d
    if not e and not more: break
    q=p+f'\n\n<前回のデータ>\n{j["result"]}\n</前回のデータ>\n\n'+('前回のデータには次の違反がある。違反を直して、全体を書き直す。\n'+'\n'.join(e)+'\n\n' if e else '前回のデータに書式の違反は無い。')+('次の点も見直して、全体を書き直す。見直して正しければ、そのままにする。\n'+'\n'.join(more) if more else '')
    if more and not e: e=['見直し中']
if e and good: d,e=good,[];print('見直し前のデータを使う')
json.dump(d,open(sys.argv[2],'w'),ensure_ascii=False,indent=1); print('入力',len(src),'字、費用',round(cost,3)); sys.exit(bool(e))
