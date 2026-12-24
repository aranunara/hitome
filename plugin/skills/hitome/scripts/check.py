"""図のデータの検査。check(データ, 出来事の一覧) は違反の一覧を返す。
使い方: python3 check.py data.json events.json   違反があれば終了コード1"""
from difflib import SequenceMatcher
import datetime,json,re,sys,unicodedata
from ask import grams,head,plain
size=lambda s:sum(1 if unicodedata.east_asian_width(c) in 'WFA' else .5 for c in s)
flat=lambda s:re.sub(r'[\s*`]+','',s) # 強調とコードの記号は、写すときに落ちることが多いので見ない
KEYS={'選択':{'名前','根拠','選ばなかった案','覆した発言','番号'},'変更':{'根拠','番号'},'問題':{'名前','根拠','きっかけ','番号'}}
OPTIONAL={'選ばなかった案','覆した発言','番号'}
# 返答が、次は人間の番だと伝えている所。AI は人間を「〜さん」と名前で呼ぶことがある
TURN=r'次は.{0,8}(?:人間|あなた|(?!客さん|皆さん)[一-龠々ァ-ヴー]{1,6}さん)'
def assign(D,EV):
    """発言の ID ごとに行の番号を返す。範囲に無い発言は、直前の発言と同じ行に入れる"""
    H=[e['id'] for e in EV['events'] if e['id'][0]=='H']; A={}; bad=[]
    for n,r in enumerate(D.get('行') or []):
        for x in r.get('発言') or []:
            m=re.fullmatch(r'H(\d+)(?:\s*[-〜~]\s*H?(\d+))?',str(x))
            if not m or int(m[1])<1 or int(m[2] or m[1])>len(H) or int(m[2] or m[1])<int(m[1]): bad.append(f'{n+1}行目: 発言の範囲 {x} が読めない(H1〜H{len(H)})'); continue
            for k in range(int(m[1]),int(m[2] or m[1])+1):
                if A.get(f'H{k}',n)!=n: bad.append(f'発言 H{k} が、{A[f"H{k}"]+1}行目と{n+1}行目の両方にある')
                A[f'H{k}']=n
    p=0; gap=[]
    for h in H:
        if h not in A: gap.append(h); A[h]=p
        p=A[h]
    return A,bad,gap
related=lambda r:[i for i in r.get('関わる発言') or [] if isinstance(i,str)]
def handed(D,EV):
    """渡した出来事の ID ごとに、行の番号を返す"""
    return {i:n for n,r in enumerate(D.get('行') or []) for i in r.get('渡した') or []}
# 人間の待ちの名前は、動作で終わる。「出力のPR」では、読むのかマージするのかが分からない
ACT=re.compile(r'(?:[うくぐすつぬぶむる]|レビュー|確認|判断|判定|決定|承認|許可|実行|依頼|相談|連絡|共有|採用|マージ|回答|返信|選択)$')
def cover(q,t):
    """引用 q の2文字の並びのうち、本文 t の1文か続く2文にあるものの割合"""
    a=grams(q); S=[s for s in re.split(r'(?<=[。\n])',t) if s.strip()]; return max((len(a&grams(S[i]+(S[i+1] if i+1<len(S) else '')))/max(1,len(a)) for i in range(len(S))),default=0)
WORD=re.compile(r'[A-Za-z][A-Za-z0-9_.-]+|[ァ-ヴー]{2,}|[一-龠]')
def words(n,t):
    """名前 n の語のうち、本文 t にあるものの割合。英字とカタカナの語は、漢字1字の3倍に数える"""
    w={x.lower() for x in WORD.findall(n)}; g=lambda x:3 if len(x)>1 else 1; return sum(g(x) for x in w if x in t.lower())/max(1,sum(map(g,w)))
# PR か Issue の話だと分かる名前には、番号が要る。「自動マージを使う」のような決まりの名前には要らないので、マージとレビューは、待っているものだけで見る
NAMED=re.compile(r'PR|Issue|issue|プルリク'); ABOUT=re.compile(NAMED.pattern+r'|マージ|レビュー|Ready')
def about(w,o): return(ABOUT if '待ち' in o or w.endswith('ほかの待ち') else NAMED).search(o.get('名前') or '')
def ids(v):
    """「Q3 Q7-Q12」を ID の並びにする"""
    out=[]
    for m in re.finditer(r'Q(\d+)(?:\s*[-〜~]\s*Q?(\d+))?',' '.join(v) if isinstance(v,list) else str(v or '')): out+=[f'Q{k}' for k in range(int(m[1]),int(m[2] or m[1])+1)]
    return out
def spread(K):
    """尋ねた項目を、ID ごとの (扱い, 名前) にする"""
    return {**{i:('済み',None) for i in ids(K.get('済み'))},**{i:('待ち',n) for n,v in(K.get('待ち') or {}).items() for i in ids(v)}}
def gather(S,why=None):
    """spread の逆"""
    W={}; [W.setdefault(n,[]).append(i) for i,(k,n) in S.items() if k=='待ち']; L=[i for i,(k,_) in S.items() if k=='済み']; why={i:g for i,g in(why or {}).items() if i in L}
    return {**({'待ち':{n:' '.join(v) for n,v in W.items()}} if W else {}),**({'済み':' '.join(L)} if L else {}),**({'済みの根拠':why} if why else {})}
def settle(EV):
    """尋ねた項目を、記録から分ける。返すのは、人間が答えた発言(項目ごと。無ければ None)と、答えたかどうかを AI に確かめさせる項目。
    確かめさせるのは、尋ねたあとに人間がその相手へ何も言っていないものと、最近の返答(このセッションは最後の3つ、別のペインは最後の1つ)で尋ねたもの。それより前のものは、AI が尋ね直していないので、答えがあったと見なす。
    対象の PR が、尋ねたあとにすべてマージされたか閉じられた項目は、もう待っていない"""
    talk={}; reply={}; ans={}; ask=set()
    for e in EV['events']: # 別のペインには、このセッションからの追加の依頼も答えになる
        p=0 if e['kind']=='発言' else e.get('pane') if e['kind'] in('渡した先への発言','渡す') else None
        if p is not None: talk.setdefault(p,[]).append((e['t'],e['id']))
        p=0 if e['kind']=='返答' else e.get('pane') if e['kind']=='渡した先の返答' else None
        if p is not None: reply.setdefault(p,[]).append(e['t'])
    for q in EV.get('asks') or []:
        ans[q['id']]=q.get('ans') or next((i for t,i in talk.get(q['pane'],[]) if t>q['t']),None)
        if not q.get('ans') and not closed(q.get('refs'),EV,q['t']) and(ans[q['id']] is None or q['t']>=(reply.get(q['pane'],[])[-1 if q['pane'] else -3:] or [''])[0]): ask.add(q['id'])
    return ans,ask
def closed(K,EV,after=''):
    """番号がどれも、after よりあとにマージされたか閉じられたか"""
    R=EV.get('refs') or {}; return bool(K) and all((R.get(k) or {}).get('closed') and R[k]['closed']>=after for k in K)
def number(x,EV,src=None):
    """「#12」を、記録の番号の書き方に直す。分からなければ None"""
    k=re.sub(r'^(?:PR|Issue)?\s*#?(?=\d+$)','',str(x).strip()); R=EV.get('refs') or {}
    if k in R: return k
    return next((r for r in(src or {}).get('refs') or [] if r.endswith('#'+k)),None)
def things(D):
    """名前か根拠を持つ項目を、(場所, 項目) で順に返す"""
    for n,r in enumerate(D.get('行') or []):
        for o in r.get('出来事') or []: yield f'{n+1}行目 {o.get("id")}',o
        for k in('終わり','今'):
            if isinstance(r.get(k),dict): yield f'{n+1}行目 {k}',r[k]
        for o in(r.get('今') or {}).get('ほかの待ち') or []: yield f'{n+1}行目 ほかの待ち',o
    for o in D.get('ほかに決めたこと') or []: yield 'ほかに決めたこと',o
def mend(D,EV):
    """決まった計算で直せる誤りを直す。AI に書き直させる回数を減らす"""
    E={e['id']:e for e in EV['events']}; Q={q['id']:q for q in EV.get('asks') or []}; order={e['id']:n for n,e in enumerate(EV['events'])}; R=D.get('行') or []; D.pop('章',None)
    done=(D.get('尋ねた項目') or {}).get('済みの根拠') if isinstance(D.get('尋ねた項目'),dict) else None
    for w,o in[*things(D),*(('済み',{'根拠':g}) for g in(done or {}).values())]: # 根拠の ID だけが違うときは、原文のある出来事に直す
        for g in[o.get('根拠'),o.get('再開'),*[x.get('根拠') for x in o.get('選ばなかった案') or []]]:
            if not isinstance(g,dict) or not isinstance(g.get('原文'),str): continue
            q=flat(g['原文']); at=E.get(g.get('id')) or Q.get(g.get('id'))
            if q and not(at and q in flat(at['text'])):
                hit=[e['id'] for e in EV['events'] if q in flat(e['text'])] or [i for i in Q if q in flat(Q[i]['text'])]
                if hit: g['id']=min(hit,key=lambda i:abs(order.get(i,0)-order.get(o.get('id'),0)))
                elif at: # 写し間違いは、よく似た文があれば、その文に直す
                    l=max((x.strip() for x in re.split(r'\n|(?<=[。?？])',at['text']) if x.strip()),key=lambda x:SequenceMatcher(None,q,flat(x)).ratio(),default='')
                    if SequenceMatcher(None,q,flat(l)).ratio()>=.75: g['原文']=l[:60]
            at=E.get(g.get('id')) or Q.get(g.get('id')); q=flat(g['原文'])
            if at and 0<len(q)<10: # 短い引用は、その行の先頭か末尾の60字に広げる
                g['原文']=next((x for l in at['text'].split('\n') for x in(l.strip()[:60],l.strip()[-60:]) if q in flat(x)),g['原文'])
        src=E.get((o.get('根拠') or {}).get('id')) or Q.get((o.get('根拠') or {}).get('id')) or {}
        K=[number(x,EV,src) or x for x in(o.get('番号') or [])]; L=[k for k in K if k in(EV.get('refs') or {})]; K=L or([] if K and not about(w,o) else K) # どの本文にも無い番号は出さない
        if '番号' not in o and(about(w,o) or not w.split(' ')[-1][:1] in 'HE' and w!='ほかに決めたこと'): # 今の状態と終わりは、引用した原文に番号があれば、書き漏れを補う。決めたことは、話のついでに出た番号かもしれないので補わない
            K=[k for k in src.get('refs') or [] if re.search(rf'(?<!\d){k.split("#")[-1]}(?!\d)',str((o.get('根拠') or {}).get('原文')))] or(E.get(o.get('id'),{}).get('refs') or [] if E.get(o.get('id'),{}).get('who')=='GitHub' else [])
        if '待ち' in o or w.endswith('ほかの待ち'): K=[k for k in K if not closed([k],EV)] or K # 待っているのは、まだ片付いていないものだけ
        if K or '番号' in o or not about(w,o): o['番号']=list(dict.fromkeys(K))[:3]
    A,_,_=assign(D,EV)
    for n,r in enumerate(R):
        L=r.get('出来事') or []
        if all(o.get('id') in order for o in L): L.sort(key=lambda o:order[o['id']])
        for o in L:
            i=o.get('id')
            if i in A and A[i]!=n and i not in related(r): r.setdefault('関わる発言',[]).append(i)
        if r.get('関わる発言'): r['関わる発言']=[i for i in r['関わる発言'] if A.get(i)!=n]
        z=r.get('終わり')
        if isinstance(z,dict) and str(z.get('id'))[:1]=='S' and z['id'] in E: # 今の状態ではなく、終わりを伝えた返答を指す
            p=E[z['id']].get('pane'); b=[e['id'] for e in EV['events'] if(e['kind']=='渡した先の返答' and e.get('pane')==p if p else e['kind']=='返答')]
            if b: z['id']=b[-1]
        late=max((order[h] for h in A if A[h]==n),default=-1)
        if isinstance(z,dict) and z.get('種類')!='変更' and order.get(z.get('id'),late)<late: # 終わったあとに、この行の発言が続いたときは、その発言への返答を終わりにする
            z['id']=next((e['id'] for e in EV['events'] if e['kind']=='返答' and order[e['id']]>late),z['id'])
        a=r.get('今')
        if isinstance(a,dict) and a.get('id') in E:
            e=E[a['id']]; idle='待ち' not in a and e.get('who')!='GitHub' and not e.get('alive')
            if idle and '再開' not in a: a['再開']=None
            if not idle: a.pop('再開',None)
    M=D.get('ほかに決めたこと') or []; own={(o.get('id'),o.get('名前')) for r in R for o in r.get('出来事') or []}
    M=[x for x in M if(x.get('id'),x.get('名前')) not in own]
    if all(x.get('id') in order for x in M): M.sort(key=lambda x:order[x['id']])
    if M: D['ほかに決めたこと']=M
    else: D.pop('ほかに決めたこと',None)
    ans,ask=settle(EV); K=D.get('尋ねた項目') or {}; S={i:v for i,v in spread(K).items() if i in Q and(i in ask or v[0]=='待ち')}
    K=gather({i:S[i] for i in Q if i in S},K.get('済みの根拠'))
    if K: D['尋ねた項目']=K
    else: D.pop('尋ねた項目',None)
    return D
def patch(D,P):
    """差分 P を、データ D に重ねる"""
    D=json.loads(json.dumps(D)); R=D.setdefault('行',[])
    for n in P.get('消す行') or []: R[:]=[r for r in R if r.get('名前')!=n]
    for r in P.get('行') or []:
        old=r.pop('前の名前',None) or r.get('名前'); k=next((k for k,x in enumerate(R) if x.get('名前')==old),None)
        if k is None: R.append(r)
        else: R[k]=r
    for k in('題','ほかに決めたこと'):
        if k in P: D[k]=P[k]
    if P.get('尋ねた項目'): a=D.get('尋ねた項目') or {}; b=P['尋ねた項目']; D['尋ねた項目']=gather({**spread(a),**spread(b)},{**(a.get('済みの根拠') or {}),**(b.get('済みの根拠') or {})})
    return D
ROUTINE=re.compile(r'push|マージ|コミット|merge|ラベル|Draft|Ready|レビュー|PR (?:を|の)?(?:出|作)|再実行|再開|起動')
def shown(D):
    """図に名前がある発言の ID ごとの、名前の数。作業を始めさせた発言と終わらせた発言は、行の名前で答えたことになる"""
    N={}; L=[o.get('id') for r in D.get('行') or [] for o in[*(r.get('出来事') or []),*filter(None,[r.get('終わり')])]]+[o.get('id') for o in D.get('ほかに決めたこと') or []]+[re.match(r'H\d+',str(r['発言'][0]))[0] for r in D.get('行') or [] if r.get('発言') and str(r['発言'][0])[:1]=='H']
    for i in L: N[i]=N.get(i,0)+1
    return N
def unseen(D,EV):
    """人間が内容を決めたのに、図にその答えが無い項目。push やマージの許可のような、作業の進め方だけの答えは数えない。
    1つの発言で複数の項目に答えたときは、その発言の名前の数だけを、図にあると見る"""
    ans,_=settle(EV); S=spread(D.get('尋ねた項目') or {}); N=shown(D); out=[]
    for q in EV.get('asks') or []:
        h=ans[q['id']]
        if not h or S.get(q['id'],('',))[0]=='待ち' or (re.search(r'push|マージ|merge|コミット',q['text']) if q.get('ans') else q['pane'] or ROUTINE.search(head(q['text']))): continue
        if N.get(h): N[h]-=1
        else: out.append(q['id'])
    return out
def doubt(D,EV):
    """誤りと決められないが、見直させる所。1度だけ促す"""
    out=[]; Q={q['id']:q for q in EV.get('asks') or []}; ev=EV['events']; ix={e['id']:n for n,e in enumerate(ev)}
    left=6-len(D.get('ほかに決めたこと') or []); ans,_=settle(EV) # 書き足す場所が残っているときだけ、決定の書き漏れを尋ねる
    lost=unseen(D,EV)
    if left>0 and lost: out.append(f'次の項目は、人間が答えたのに、図に名前が無い。作業の進め方だけでなく内容を決めた答えなら、ほかに決めたこと か 選択 に加える(ほかに決めたこと は、あと{left}つまで): '+'、'.join(f'{i}「{head(Q[i]["text"])[:40]}」(答え {ans[i]})' for i in lost[-8:]))
    for r in D.get('行') or []:
        for o in r.get('出来事') or []:
            if o.get('種類')!='問題' or o.get('id') not in ix: continue
            h=next((e for e in ev[:ix[o['id']]] if e['id'][0]=='H' and words(o.get('名前') or '',e.get('said') or e['text'])>=.6),None)
            if h: out.append(f'{o["id"]}: 問題「{o["名前"]}」は、先に人間が {h["id"]} で指摘していないか。人間が先に指摘した問題は、AI が見つけたと読まれるので、問題 に置かない')
    return out
SOFT=re.compile(r'名前が[\d.]+字|名前の合計が|題が[\d.]+字|番号 が無い|番号が無い|人間がする動作で書く|出来事に読める|渡す相手を書く|同じ内容を、先に')
def soft(x):
    """書き方だけの違反。直しきれなかったときは、図を出さないより、そのまま出すほうがよい"""
    return bool(SOFT.search(x))
def load(t):
    m=re.search(r'```(?:json)?\s*\n(.*?)\n```',t,re.S); return json.loads(m[1] if m else t)
def check(D,EV):
    err=[]; E={e['id']:e for e in EV['events']}; T=lambda i:datetime.datetime.fromisoformat(E[i]['t']); names=[]; seen={}; marks=0; Q={q['id']:q for q in EV.get('asks') or []}
    order={e['id']:n for n,e in enumerate(EV['events'])}
    def name(s,w):
        if not isinstance(s,str) or not s.strip(): err.append(f'{w}: 名前が空'); return
        names.append(s)
        if size(s)>14: err.append(f'{w}: 名前が{size(s):g}字(上限12): {s}')
        if re.search(r'\d{1,2}[::]\d{2}|\d{1,2}時',s): err.append(f'{w}: 名前に時刻がある: {s}')
        if 'あなた' in s: err.append(f'{w}: 名前に「あなた」がある: {s}')
        if re.search(r'#\s?\d',s): err.append(f'{w}: 名前に番号がある: {s}。番号 に書く')
    def proof(g,w):
        if not isinstance(g,dict) or set(g)!={'id','原文'}: err.append(f'{w}: 根拠は id と 原文 で書く'); return
        if g['id'] not in E and g['id'] not in Q: err.append(f'{w}: 根拠の {g["id"]} が無い'); return
        q=flat(g['原文']); t=flat((E.get(g['id']) or Q[g['id']])['text'])
        if not q or q not in t: err.append(f'{w}: 根拠の原文が {g["id"]} に無い: {g["原文"]}')
    def keys(o,need,opt,w):
        x=set(o)-need-opt; m=need-set(o)
        if x: err.append(f'{w}: 書けない項目 {"、".join(sorted(x))}')
        if m: err.append(f'{w}: 足りない項目 {"、".join(sorted(m))}')
    keys(D,{'題','行'},{'ほかに決めたこと','尋ねた項目'},'全体'); A,bad,_=assign(D,EV); err+=bad
    if size(re.sub(r'(?:PR|Issue)?\s*#\d+[・、]?','',D.get('題','')))>40 or not D.get('題'): err.append(f'題が{size(D.get("題","")):g}字(1〜40)')
    if re.search(r'\d{1,2}[::]\d{2}|あなた',D.get('題','')): err.append('題に時刻か「あなた」がある')
    KNOWN=EV.get('refs') or {}
    if KNOWN and re.search(r'(?:PR|Issue)(?!\s*#?\d)',re.sub(r'(?:PR|Issue)\s*#\d+(?:\s*[・、と]\s*#\d+)*','',D.get('題',''))): err.append(f'題の「PR」「Issue」に番号が無い。番号を書くか、作業の名前で書く: {D["題"]}')
    err+=[f'題の番号 #{n} が、どの本文にも無い' for n in re.findall(r'#(\d+)',D.get('題','')) if KNOWN and not any(k.split('#')[-1]==n for k in KNOWN)]
    for w,o in things(D):
        K=o.get('番号') or []; src=(E.get((o.get('根拠') or {}).get('id')) or Q.get((o.get('根拠') or {}).get('id')) or {}) if isinstance(o.get('根拠'),dict) else {}
        if not isinstance(K,list) or len(K)>3: err.append(f'{w}: 番号 は ["#12"] の形で、3つまで'); continue
        bad=[x for x in K if number(x,EV,src) is None]
        if bad: err.append(f'{w}: 番号 {"、".join(map(str,bad))} が、どの本文にも無い')
        if '番号' not in o and about(w,o) and KNOWN: err.append(f'{w}: 「{o["名前"]}」に 番号 が無い。どの PR か Issue かを書く。まだ PR が無いときは "番号":[] と書く'+(f'。{o["根拠"]["id"]} にある番号は '+'、'.join('#'+k if k.isdigit() else k for k in src['refs'][:8]) if src.get('refs') else ''))
    R=D.get('行') or []
    if not R: err.append('行が無い')
    if len(R)>12: err.append(f'行が{len(R)}本(上限12)')
    if sum('今' in r for r in R)>6: err.append('続いている行が6本を超えている。目的の近いものをまとめる')
    if len({r.get('名前') for r in R})<len(R): err.append('同じ名前の行がある')
    ends={}; given={}
    for n,r in enumerate(R):
        w=f'{n+1}行目'; keys(r,{'名前','発言','出来事'},{'終わり','今','渡した','関わる発言'},w); name(r.get('名前'),w)
        h=next((x for x in r.get('発言') or []),None); h=E.get(str(h).split('-')[0],{})
        if h.get('said') and h['id'] not in {o.get('id') for o in r.get('出来事') or [] if o.get('種類') in('選択','変更')}: err.append(f"{w}: 最初の発言 {h['id']} は、質問への答えである。依頼ではないので、選んだ内容を 選択 として 出来事 に書く")
        if ('終わり' in r)==('今' in r): err.append(w+': 終わり か 今 の、どちらか一方で閉じる')
        L=r.get('出来事') or []; last=None
        for i in r.get('関わる発言') or []:
            if i not in A: err.append(f'{w} 関わる発言: {i} は人間の発言でない'); continue
            if A[i]==n: err.append(f'{w} 関わる発言: {i} は、この行の「発言」に入っている')
            z=(r.get('終わり') or {}).get('id')
            if z in E and order[i]>order[z]: err.append(f'{w} 関わる発言: {i} が、行の終わり {z} より後にある')
            if L and L[0].get('種類')=='変更' and L[0].get('id') in E and order[i]<order[L[0]['id']]: err.append(f'{w} 関わる発言: {i} が、行の始まりの変更より前にある')
        if not L and n not in A.values() and not r.get('渡した') and not related(r): err.append(w+': 発言も出来事も無い')
        for i in r.get('渡した') or []:
            if i not in E or E[i]['kind']!='渡す': err.append(f'{w} 渡した: {i} は、種類が「渡す」の出来事でない'); continue
            if i in given: err.append(f'{w} 渡した: {i} が、{given[i]+1}行目にもある')
            given[i]=n; z=(r.get('終わり') or {}).get('id')
            if z in E and order[i]>=order[z]: err.append(f'{w} 渡した: {i} が、行の終わり {z} より後にある')
            if L and L[0].get('種類')=='変更' and L[0].get('id') in E and order[i]<order[L[0]['id']]: err.append(f'{w} 渡した: {i} が、行の始まりの変更より前にある')
        for k,o in enumerate(L):
            i=o.get('id'); y=o.get('種類'); v=f'{w} {i}'
            if i not in E: err.append(f'{v}: 出来事が無い'); continue
            if y not in KEYS: err.append(f'{v}: 種類 {y} は無い'); continue
            keys(o,{'id','種類'}|(KEYS[y]-OPTIONAL),KEYS[y]&OPTIONAL,v)
            if last and order[i]<=order[last]: err.append(f'{v}: 時刻の順でない')
            last=i; human=i[0]=='H'
            if human!=(y in('選択','変更')): err.append(f'{v}: {y} に使えない出来事')
            if i[0]=='S': err.append(f'{v}: 今の状態は「今」にだけ使う')
            if human:
                if (i,n) in seen: err.append(f'{v}: 同じ行に2つある')
                seen[i,n]=1
                if A.get(i)!=n and i not in related(r): err.append(f'{v}: この行の「発言」にも「関わる発言」にも無い')
            if '名前' in KEYS[y]: name(o.get('名前'),v); marks+=1
            if y=='選択' and re.search(r'(終了|完了|開始|停止|再開|解消|発生)$',o.get('名前') or ''): err.append(f'{v}: 「{o["名前"]}」は、その時刻に起きた出来事に読める。人間が決めた内容だと分かる言い方にする(「〜させる」「〜の条件は〜」)')
            if '根拠' in KEYS[y]: proof(o.get('根拠'),v)
            if y=='選択' and isinstance(o.get('根拠'),dict) and order.get(o['根拠'].get('id'),0)>order[i]: err.append(f'{v}: 根拠が選択より後')
            for x in o.get('選ばなかった案') or []:
                keys(x,{'名前','根拠'},set(),v); name(x.get('名前'),v); proof(x.get('根拠'),v)
                if isinstance(x.get('根拠'),dict) and order.get(x['根拠'].get('id'),0)>order[i]: err.append(f'{v}: 選ばなかった案の根拠が選択より後')
            if len(o.get('選ばなかった案') or [])>2: err.append(f'{v}: 選ばなかった案は2つまで')
            if o.get('種類')=='問題' and '不採用' in (o.get('名前') or ''): err.append(f'{v}: 問題の名前に「不採用」と書かない。人間が選ばなかった案と区別できない')
            if o.get('種類')=='選択' and E.get(i,{}).get('said') and 'ほかの選択肢' in E[i].get('text','') and not o.get('選ばなかった案'): err.append(f'{v}: 質問への答えには「ほかの選択肢」がある。選ばなかった案 を書く')
            z=o.get('覆した発言')
            if z is not None:
                proof(z,v+' 覆した発言'); j=(z if isinstance(z,dict) else {}).get('id')
                if j in E and (j[0]!='H' or order[j]<=order[i]): err.append(f'{v}: 覆した発言は、この選択より後の人間の発言にする')
                elif j in E and not any(p.get('id')==j and p.get('種類') in('選択','変更') for q in R for p in q.get('出来事') or []): err.append(f'{v}: 覆した発言 {j} が、選択 としてどの行にも無い。何に変えたかが分かるように、{j} も 選択 として置く')
            if y=='変更' and k: err.append(f'{v}: 変更は、新しい行の先頭に置く')
            if y=='変更' and k==0: ends.setdefault(i,[0,0])[1]+=1
            if y=='問題' and isinstance(o.get('根拠'),dict):
                b=next((e for e in EV['events'][:order[i]] if e['kind'] in('返答','渡した先の返答') and cover(str(o['根拠'].get('原文')),e['text'])>=.6),None)
                if b: err.append(f'{v}: 同じ内容を、先に {b["id"]} で人間に伝えている。id と 根拠 を {b["id"]} にする')
            if y=='問題':
                c=o.get('きっかけ'); hit=[p for q in R for p in q.get('出来事',[]) if p.get('id')==c and p.get('種類') in('選択','変更')]
                if not hit or order[c]<=order[i]: err.append(f'{v}: きっかけ は、後の選択か変更の ID にする')
        z=r.get('終わり')
        if z:
            v=w+' 終わり'; ask=re.search(TURN+r'|(?:決めて|判断して|確認して|レビューして)(?:ください|いただ)',E.get(z.get('id'),{}).get('text','')) if z.get('種類')=='完了' and E.get(z.get('id'),{}).get('kind')=='渡した先の返答' else None
            if ask and not closed(E[z['id']].get('refs'),EV,E[z['id']]['t']): err.append(f'{v}: {z["id"]} は「{ask[0]}」と、人間に判断を求めている。終わりにせず、今 の 待ち にする')
            keys(z,{'id','種類','根拠'},{'番号'},v); proof(z.get('根拠'),v); i=z.get('id')
            if i in E and [h for h in A if A[h]==n and order[h]>order[i]]: err.append(f'{v}: {i} より後の発言がこの行にある')
            if z.get('種類') not in('完了','中止','変更'): err.append(v+': 種類は 完了・中止・変更')
            if i not in E or i[0]=='S': err.append(f'{v}: {i} は使えない')
            elif last and order[i]<order[last]: err.append(v+': 最後の出来事より前')
            elif last==i and (z.get('種類')=='変更' or L[-1].get('種類')!='選択'): err.append(f'{v}: {i} は、同じ行の出来事にもある。終わりに使えるのは、選択で終わったときだけ')
            if z.get('種類')=='変更': ends.setdefault(i,[0,0])[0]+=1
        a=r.get('今')
        if a:
            v=w+' 今'; keys(a,{'id','名前'},{'待ち','根拠','ほかの待ち','再開','番号'},v); name(a.get('名前'),v); i=a.get('id')
            if i not in E or E[i]['kind']!='今の状態': err.append(f'{v}: {i} は今の状態でない')
            elif T(i)<max(T(x) for x in E if E[x]['kind']!='今の状態'): err.append(v+': 最後の出来事より前に確かめた状態')
            if E.get(i,{}).get('who')!='GitHub' and not E.get(i,{}).get('alive') and (a.get('名前') or '').endswith('中'): err.append(f'{v}: {i} は止まっている。名前を「〜中」にせず、何を待っているか、どこまで終わったかを書く')
            for x in [a] if '待ち' in a else []:
                if re.search(r'渡す|送る',x.get('名前') or '') and not re.search(r'[へに]',x['名前']): err.append(f'{v}: 「{x["名前"]}」に、渡す相手を書く')
                if not ACT.search(x.get('名前') or ''): err.append(f'{v}: 「{x.get("名前")}」は、人間がする動作で書く(「顧客へレポートを送る」「PRのレビュー」)')
            S=E.get(i,{}); q=re.search(TURN,S.get('text','')) if S.get('who')!='GitHub' and not S.get('alive') and '待ち' not in a else None
            if q and not closed(S.get('refs'),EV) and not any(A[h]==n and E[h]['t']>(S.get('last') or S['t']) for h in A): err.append(f'{v}: {i} の最後の返答は「{q[0]}」と、人間に判断を求めている。待ち と 根拠 を書く')
            for x in([a] if '待ち' in a else [])+(a.get('ほかの待ち') or []):
                K=[number(k,EV) for k in x.get('番号') or []]; t=(E.get(x.get('id')) or {}).get('last') or ''
                if closed(K,EV) and ABOUT.search(x.get('名前') or '') and not re.search(r'後|あと|次の',x['名前']): err.append(f'{v}: 「{x["名前"]}」の {"、".join(KNOWN[k]["kind"]+" #"+k for k in K)} は、{"、".join(KNOWN[k]["closed"][5:16].replace("T"," ")+" に"+KNOWN[k]["state"] for k in K)}。もう待っていないので消す。行に残る作業が無ければ、GitHub の出来事か返答を 終わり にして閉じる')
            if '待ち' in a or '根拠' in a:
                if a.get('待ち')!='人間': err.append(v+': 待ち は「人間」だけ')
                proof(a.get('根拠'),v)
            idle=i in E and '待ち' not in a and E[i].get('who')!='GitHub' and not E[i].get('alive')
            if idle!=('再開' in a): err.append(v+(': 止まっていて、次に動くのが人間でない。待ったあとに続けると書いてあれば、再開 にその原文を、無ければ null を書く' if idle else ': 再開 は、止まっていて人間を待っていない作業にだけ書く'))
            if a.get('再開') is not None:
                proof(a['再開'],v+' 再開'); g=E.get((a['再開'] if isinstance(a['再開'],dict) else {}).get('id'),{}); S=E.get(i,{})
                if g and g.get('id')!=i and not(g.get('kind') in('返答','渡した先の返答') and g.get('who')==S.get('who') and g.get('pane')==S.get('pane')): err.append(f'{v}: 再開 の根拠は、{i} か、同じ相手の返答にする')
            W=a.get('ほかの待ち') or []; used={(i,(a.get('根拠') or {}).get('原文'))} if '待ち' in a else set()
            if len(W)>3: err.append(v+': ほかの待ち は3つまで。近いものは1つの名前にまとめる')
            if W and '待ち' not in a and not a.get('再開') and E.get(i,{}).get('who')!='GitHub' and not E.get(i,{}).get('alive'): err.append(v+': 作業中でも回答待ちでもない状態を 今 にしている。ほかの待ち の1つを 今 にする')
            for x in W:
                q=v+' ほかの待ち'; keys(x,{'id','名前','根拠'},{'番号'},q); name(x.get('名前'),q); proof(x.get('根拠'),q); j=x.get('id')
                if j not in E or E[j]['kind']!='今の状態': err.append(f'{q}: {j} は今の状態でない'); continue
                src=(x.get('根拠') or {}); asked=str(src.get('id'))[:1]=='Q'
                if (j,src.get('原文')) in used: err.append(f'{q}: {j} の同じ依頼が2回ある')
                if re.search(r'渡す|送る',x.get('名前') or '') and not re.search(r'[へに]',x['名前']): err.append(f'{q}: 「{x["名前"]}」に、渡す相手を書く')
                if not ACT.search(x.get('名前') or ''): err.append(f'{q}: 「{x.get("名前")}」は、人間がする動作で書く(「出力のPRを読む」「測定の時期を決める」)')
                if E[j].get('alive') and not asked: err.append(f'{q}: {j} は作業中で、回答を待っていない')
                used.add((j,src.get('原文')))
    lost=[e['id'] for e in EV['events'] if e['kind']=='渡す' and e['id'] not in given]
    if lost: err.append(f'渡した: どの行にも無い「渡す」の出来事がある: {"、".join(lost)}')
    for i,(a,b) in ends.items():
        if (a,b)!=(1,1): err.append(f'変更 {i} は、元の行の 終わり と、新しい行の先頭の両方に置く')
    # 図に置けなかった決定と、尋ねた項目の対応
    M=D.get('ほかに決めたこと') or []; pickd={}
    for n,r in enumerate(R):
        for i in [next((h for h in sorted(A,key=lambda h:order.get(h,0)) if A[h]==n),None),(r.get('終わり') or {}).get('id')]: # 作業を始めさせた発言と、終わらせた発言は、行の名前で答えたことになる
            if i and i[0]=='H': pickd.setdefault(i,set()).add(r.get('名前'))
        for o in r.get('出来事') or []:
            if o.get('種類') in('選択','変更'): pickd.setdefault(o.get('id'),set()).add(o.get('名前') or r.get('名前'))
    if len(M)>6: err.append('ほかに決めたこと は6つまで')
    for x in M:
        w='ほかに決めたこと'; keys(x,{'id','名前','根拠'},{'番号'},w); proof(x.get('根拠'),w); i=x.get('id'); k=len(names); name(x.get('名前'),w); del names[k:]
        if i not in E or i[0]!='H' and E[i]['kind']!='渡した先への発言': err.append(f'{w}: {i} は人間の発言でない'); continue
        if any(x.get('名前') in v for v in pickd.values()): err.append(f'{w}: 「{x.get("名前")}」は、行の 選択 にもある')
        pickd.setdefault(i,set()).add(x.get('名前'))
    if [order.get(x.get('id'),0) for x in M]!=sorted(order.get(x.get('id'),0) for x in M): err.append('ほかに決めたこと が時刻の順でない')
    wait={}
    for r in R:
        a=r.get('今') or {}
        for x in ([a] if '待ち' in a else [])+(a.get('ほかの待ち') or []): wait.setdefault(x.get('名前'),set()).add((E.get(x.get('id')) or {}).get('pane') or (E.get(x.get('id')) or {}).get('who'))
    K=D.get('尋ねた項目') or {}; S=spread(K); why=K.get('済みの根拠') or {}; ans,ask=settle(EV); x=set(K)-{'待ち','済み','済みの根拠'}
    if x: err.append(f'尋ねた項目: 書けない項目 {"、".join(sorted(x))}')
    miss=[i for i in Q if i in ask and i not in S]
    if miss: err.append('尋ねた項目: 待ち にも 済み にも無い: '+'、'.join(f'{i}「{head(Q[i]["text"])[:30]}」' for i in miss))
    for i,(k,x) in S.items():
        if i not in Q: err.append(f'尋ねた項目: {i} は一覧に無い')
        elif k=='待ち' and x not in wait: err.append(f'尋ねた項目 {i}: 待ち「{x}」が、今 にも ほかの待ち にも無い')
        elif k=='済み' and i in why: proof(why[i],f'尋ねた項目 {i} 済みの根拠')
        elif k=='済み' and ans[i] is None and i in ask: err.append(f'尋ねた項目 {i}「{head(Q[i]["text"])[:30]}」: 尋ねたあとに人間が何も言っていない。待ち に入れるか、済みの根拠 に、要らなくなったと分かる原文を写す')
    if marks>9: err.append(f'名前の付く出来事が{marks}個(上限9)')
    if sum(map(size,names))>180: err.append(f'名前の合計が{sum(map(size,names)):g}字(上限150)')
    return err
if __name__=='__main__':
    x=check(load(open(sys.argv[1]).read()),json.load(open(sys.argv[2]))); print('\n'.join(x) or '書式の検査 ok'); sys.exit(bool(x))
