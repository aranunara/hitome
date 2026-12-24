"""出来事の一覧と書式の説明だけを、文脈の無い claude -p に渡し、図のデータを書かせる。ツールなし・設定なし・空のフォルダで起動する。
時間の大半は、AI が書く字数と考える量で決まる。そのため、直しと更新は差分だけを書かせ、1つのプロセスで会話を続けて入力のキャッシュを使う。
使い方(確認用): write_data.py events.json 出力 JSON [前回の events.json 前回の data.json] [--dry]"""
import json,os,shutil,subprocess,sys,tempfile,threading,time
from check import assign,check,doubt,gather,load,mend,patch,settle,soft,spread
D=os.path.dirname(os.path.abspath(__file__)); LIMIT=60000; TURNS=4
MODEL=os.environ.get('HITOME_MODEL','claude-opus-5-6'); EFFORT=os.environ.get('HITOME_EFFORT','low')
class Failed(Exception): pass
class Claude:
    """起動は、記録を読んでいる間に済ませておける。1回も尋ねなければ、API は呼ばれない"""
    def __init__(self):
        c=shutil.which('claude') or os.environ.get('CLAUDE_CODE_EXECPATH')
        if not c: raise Failed('claude コマンドが PATH に無い')
        self.err=tempfile.TemporaryFile('w+'); self.log=[]
        self.p=subprocess.Popen([c,'-p','--model',MODEL,'--effort',EFFORT,'--tools','','--setting-sources','','--strict-mcp-config','--disable-slash-commands','--no-session-persistence','--input-format','stream-json','--output-format','stream-json','--verbose','--system-prompt',open(D+'/format.md',encoding='utf-8').read()],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=self.err,text=True,encoding='utf-8',cwd=tempfile.mkdtemp())
    def ask(self,s,limit=400):
        t=time.time(); stop=threading.Timer(limit,self.p.kill); stop.start()
        try:
            self.p.stdin.write(json.dumps({'type':'user','message':{'role':'user','content':[{'type':'text','text':s}]}},ensure_ascii=False)+'\n'); self.p.stdin.flush()
            for l in self.p.stdout:
                try: j=json.loads(l)
                except ValueError: continue
                if j.get('type')!='result': continue
                if j.get('is_error'): raise Failed('claude がエラーを返した: '+str(j.get('result') or j.get('errors') or j.get('subtype'))[:800])
                u=j.get('usage') or {}; self.log.append(dict(sec=round(time.time()-t,1),out=u.get('output_tokens'),think=(u.get('output_tokens_details') or {}).get('thinking_tokens'),new=(u.get('input_tokens') or 0)+(u.get('cache_creation_input_tokens') or 0),cached=u.get('cache_read_input_tokens'),usd=j.get('total_cost_usd')))
                return j['result']
        except BrokenPipeError: pass
        finally: stop.cancel()
        self.err.seek(0); raise Failed('claude を実行できなかった: '+(self.err.read()[-800:] or f'{limit}秒以内に終わらなかった'))
    def close(self): # 記録を残さずに起動しているので、終わるのを待たない
        if self.p.poll() is None: self.p.terminate()
        try: self.p.wait(1)
        except subprocess.TimeoutExpired: self.p.kill()
def mid(s,a,b): return s if len(s)<=a+b+20 else s[:a]+' …(中略)… '+(s[-b:] if b else '')
def source(L,limit):
    """結論は返答の先頭、質問は末尾に多いので、長い本文は中間を省く。上限に収まるまで、途中の報告から順に縮める。
    今の状況は最後のやり取りで決まるので、このセッションの最後の返答は縮めない"""
    late=next((e['id'] for e in reversed(L) if e['kind']=='返答'),None)
    for k in(1,.8,.65,.52,.42,.34,.27,.21,.16,.12,.08):
        n={'発言':(1200*max(k,.25),500*max(k,.25)),'返答':(1000*k,600*k),'渡した先の返答':(500*k,250*k),'途中の報告':(400*k*k,0),'受信':(500*k,200*k),'渡す':(400*k,0),'今の状態':(800*max(k,.6),0),'マージ':(90,0),'閉じた':(90,0)}
        s='\n\n'.join(f'■ {e["id"]} {e["t"][5:16].replace("T"," ")} {e["who"]} {e["kind"]}\n'+mid(e["text"],*((1800,900) if e['id']==late else map(int,n.get(e["kind"],(300,0))))) for e in L if e['kind']!='途中の報告' or 400*k*k>=40)
        if len(s)<=limit: break
    return s
def listed(EV,known=()):
    """尋ねた項目の一覧。AI に確かめさせるものと、参考にするものに分ける。known は、前回までに見終えたもの"""
    ans,ask=settle(EV); name={p['n']:p['name'] for p in EV['panes']}; L=EV.get('asks') or []
    line=lambda q,n:f'{q["id"]} {q["t"][5:16].replace("T"," ")} '+(name.get(q['pane'],'') if q['pane'] else 'このセッション')+(f' 答え {ans[q["id"]]}' if q['id'] not in ask else '' if ans[q['id']] else ' 未回答')+': '+mid(q['text'],n,0)
    A=[line(q,90) for q in L if q['id'] not in ask and q['id'] not in known]; B=[line(q,200) for q in L if q['id'] in ask]
    return ('\n\n■■ 答えがあった項目(仕分けなくてよい)\n'+'\n'.join(A) if A else '')+('\n\n■■ 確かめる項目(このセッションか別のペインの AI が、人間に尋ねたか頼んだもの)\n'+'\n'.join(B) if B else '')
NOW='\n\n■■ 書き方\n長く考えずに、すぐに JSON を書き始めてください。字数や書式の細かい確認は不要です。違反があれば、あとで直す所を知らせます。' # 考える量がおよそ半分になる。データの内容は、有無で変わらなかった
def fresh(EV):
    a=listed(EV); return '次の出来事の一覧から、図のデータを書いてください。\n「■」で始まる行が、出来事の ID、時刻、主体、種類で、その下が本文です。\n\n'+source(EV['events'],LIMIT-len(a))+a+NOW
def same(e): return (e['who'],e.get('pane') or tuple(e.get('refs') or [])) if e['kind']=='今の状態' else (e['t'],e['kind'],e['text'][:80])
def carry(EV0,D0,EV):
    """前回のデータの ID を、今の一覧の ID に直す。出来事が増えると番号がずれる"""
    N={same(e):e['id'] for e in EV['events']}; M={e['id']:N.get(same(e)) for e in EV0['events']}
    q=lambda x:(x['t'],x['pane'],x['text'][:60]); N={q(x):x['id'] for x in EV.get('asks') or []}; M.update({x['id']:N.get(q(x)) for x in EV0.get('asks') or []})
    A,_,_=assign(D0,EV0); out=json.loads(json.dumps(D0))
    def walk(o):
        if isinstance(o,dict): return {k:M.get(v) or v if k in('id','きっかけ') and isinstance(v,str) else walk(v) for k,v in o.items()}
        return [walk(x) for x in o] if isinstance(o,list) else o
    K=out.pop('尋ねた項目',None) or {}; S={M[i]:v for i,v in spread(K).items() if M.get(i)}; out=walk(out)
    for n,r in enumerate(out['行']):
        L=[]
        for x in sorted(int(M[h][1:]) for h in A if A[h]==n and M.get(h)):
            if L and x==L[-1][1]+1: L[-1][1]=x
            else: L.append([x,x])
        r['発言']=[f'H{a}' if a==b else f'H{a}-H{b}' for a,b in L]
        for k in('渡した','関わる発言'):
            if r.get(k): r[k]=[M[i] for i in r[k] if M.get(i)]
    if S: out['尋ねた項目']=gather(S,{M[i]:walk(g) for i,g in(K.get('済みの根拠') or {}).items() if M.get(i)})
    return out
def brief(d): return json.dumps({k:v for k,v in d.items() if k!='行'},ensure_ascii=False,separators=(',',':'))[:-1]+',"行":[\n'+',\n'.join(json.dumps(r,ensure_ascii=False,separators=(',',':')) for r in d.get('行') or [])+'\n]}'
def update(EV0,EV,now):
    """前回の図のデータと、そのあとに増えた出来事だけを渡す。増えた量が多いときは None を返し、初めから書かせる"""
    old={same(e) for e in EV0['events']}; new=[e for e in EV['events'] if same(e) not in old or e['kind']=='今の状態']; add=[e for e in new if e['kind']!='今の状態']
    if len(add)>.4*len(EV['events']) or sum(e['kind']=='発言' for e in add)>12: return None
    last=max(e['t'] for e in EV0['events'] if e['kind']!='今の状態'); known={q['id'] for q in EV.get('asks') or [] if q['t']<=last}
    talk='\n'.join(f'{e["id"]} {e["t"][5:16].replace("T"," ")} '+mid(e["text"],90,0).replace('\n',' ') for e in EV['events'] if e['kind']=='発言' and same(e) in old)
    return '前回の図のデータと、そのあとに増えた出来事から、データを今の状況に合わせる差分を書いてください。\n「■」で始まる行が、出来事の ID、時刻、主体、種類で、その下が本文です。\n\n<前回のデータ>\n'+brief(now)+'\n</前回のデータ>\n\n■■ 前回までの人間の発言(抜粋)\n'+talk+'\n\n■■ 増えた出来事と、今の状態\n\n'+source(new,LIMIT//2)+listed(EV,known)+NOW
def write(EV,old=None,ai=None):
    """図のデータと、呼び出しごとの記録を返す。old は前回の (出来事, データ)"""
    ai=ai or Claude(); now=good=q=None
    try:
        if old:
            now=mend(carry(*old,EV),EV); q=update(old[0],EV,now); e=check(now,EV) if q else []
            if q and e: q+='\n\n前回のデータには、今の状況に合わない所がある。これも差分で直す。\n'+'\n'.join(e)
            if not q: now=None
        q=q or fresh(EV); fixing=bool(now)
        for n in range(TURNS):
            try: x=load(ai.ask(q)); d=mend(patch(now,x) if now else x,EV); e=check(d,EV)
            except(ValueError,AttributeError,KeyError,TypeError) as z: d=None; e=['データとして読めない: '+repr(z)[:200]]
            more=[]
            if d and not n and not fixing:
                try: more=doubt(d,EV)
                except(AttributeError,KeyError,TypeError): pass
            ai.log[-1].update(bad=e,more=more); now=d or now
            if d and not e: good=d
            if good is d and d and not more: break
            q='\n\n'.join(filter(None,['次の違反がある。直す差分を書いてください。\n'+'\n'.join(e) if e else '',('次の点も見直し、' if e else '書式の違反は無い。次の点を見直し、')+'変える所があれば差分に書いてください。正しければ、そのままにします。変える所が1つも無ければ {} とだけ書いてください。\n'+'\n'.join(more) if more else ''])) if now else 'データとして読めなかった。書式のとおりに、全体を書き直してください。\n'+'\n'.join(e)
        if not good and now and all(map(soft,check(now,EV))): good=now # 書き方だけの違反が残ったときは、そのまま使う
        if not good: raise Failed('検査に合格するデータを作れなかった。\n'+'\n'.join(e[:12]))
        return good,ai.log
    finally: ai.close()
if __name__=='__main__':
    a=[x for x in sys.argv[1:] if x[:2]!='--']; r=lambda p:json.load(open(p)); EV=r(a[0]); old=(r(a[2]),r(a[3])) if len(a)>3 else None
    if '--dry' in sys.argv: s=old and update(old[0],EV,mend(carry(*old,EV),EV)) or fresh(EV); print(s if '--show' in sys.argv else f'入力 {len(s)} 字'); sys.exit()
    try: d,log=write(EV,old)
    except Failed as x: sys.exit(str(x))
    json.dump(d,open(a[1],'w'),ensure_ascii=False,indent=1); [print(l) for l in log]
