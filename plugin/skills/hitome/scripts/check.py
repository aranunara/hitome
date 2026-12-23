"""図のデータの検査。check(データ, 出来事の一覧) は違反の一覧を返す。
使い方: python3 check.py data.json events.json   違反があれば終了コード1"""
import datetime,json,re,sys,unicodedata
from ask import grams,head,plain
size=lambda s:sum(1 if unicodedata.east_asian_width(c) in 'WFA' else .5 for c in s)
flat=lambda s:re.sub(r'\s+','',s)
KEYS={'選択':{'名前','根拠','選ばなかった案','覆した発言'},'変更':{'根拠'},'問題':{'名前','根拠','きっかけ'}}
OPTIONAL={'選ばなかった案','覆した発言'}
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
ACT=re.compile(r'(?:[うくぐすつぬぶむる]|レビュー|確認|判断|判定|決定|承認|マージ|回答|返信|選択)$')
def cover(q,t):
    """引用 q の2文字の並びのうち、本文 t の1文か続く2文にあるものの割合"""
    a=grams(q); S=[s for s in re.split(r'(?<=[。\n])',t) if s.strip()]; return max((len(a&grams(S[i]+(S[i+1] if i+1<len(S) else '')))/max(1,len(a)) for i in range(len(S))),default=0)
WORD=re.compile(r'[A-Za-z][A-Za-z0-9_.-]+|[ァ-ヴー]{2,}|[一-龠]')
def words(n,t):
    """名前 n の語のうち、本文 t にあるものの割合。英字とカタカナの語は、漢字1字の3倍に数える"""
    w={x.lower() for x in WORD.findall(n)}; g=lambda x:3 if len(x)>1 else 1; return sum(g(x) for x in w if x in t.lower())/max(1,sum(map(g,w)))
def doubt(D,EV):
    """誤りと決められないが、見直させる所。書き直しを1度だけ促す"""
    out=[]; Q={q['id']:q for q in EV.get('asks') or []}; K=D.get('尋ねた項目') or {}; ev=EV['events']; ix={e['id']:n for n,e in enumerate(ev)}; same={}
    for i,k in K.items():
        if i not in Q or not isinstance(k,dict) or '答え' not in k: continue
        if k.get('図'): same.setdefault((Q[i]['t'],Q[i]['pane'],k['図']),[]).append(i)
        elif Q[i]['pane']==0: out.append(f'{i}「{head(Q[i]["text"])[:40]}」は、答え を {k["答え"]} としているが、図 が無い。決めた内容が作業の進め方だけでなければ、ほかに決めたこと に書いて、図 にその名前を書く')
    out+=[f'{"、".join(v)} は別々の項目なのに、どれも「{k[2]}」にしている。この名前だけで全部の答えが分からなければ、分からない項目を ほかに決めたこと に書く' for k,v in same.items() if len(v)>1]
    for r in D.get('行') or []:
        for o in r.get('出来事') or []:
            if o.get('種類')!='問題' or o.get('id') not in ix: continue
            h=next((e for e in ev[:ix[o['id']]] if e['id'][0]=='H' and words(o.get('名前') or '',e.get('said') or e['text'])>=.6),None)
            if h: out.append(f'{o["id"]}: 問題「{o["名前"]}」は、先に人間が {h["id"]} で指摘していないか。人間が先に指摘した問題は、AI が見つけたと読まれるので、問題 に置かない')
    return out
def load(t):
    m=re.search(r'```(?:json)?\s*\n(.*?)\n```',t,re.S); return json.loads(m[1] if m else t)
def check(D,EV):
    err=[]; E={e['id']:e for e in EV['events']}; T=lambda i:datetime.datetime.fromisoformat(E[i]['t']); names=[]; seen={}; marks=0; Q={q['id']:q for q in EV.get('asks') or []}
    order={e['id']:n for n,e in enumerate(EV['events'])}
    def name(s,w):
        if not isinstance(s,str) or not s.strip(): err.append(f'{w}: 名前が空'); return
        names.append(s)
        if size(s)>12: err.append(f'{w}: 名前が{size(s):g}字(上限12): {s}')
        if re.search(r'\d{1,2}[::]\d{2}|\d{1,2}時',s): err.append(f'{w}: 名前に時刻がある: {s}')
        if 'あなた' in s: err.append(f'{w}: 名前に「あなた」がある: {s}')
    def proof(g,w):
        if not isinstance(g,dict) or set(g)!={'id','原文'}: err.append(f'{w}: 根拠は id と 原文 で書く'); return
        if g['id'] not in E and g['id'] not in Q: err.append(f'{w}: 根拠の {g["id"]} が無い'); return
        q=flat(g['原文']); t=flat((E.get(g['id']) or Q[g['id']])['text'])
        if not q or q not in t: err.append(f'{w}: 根拠の原文が {g["id"]} に無い: {g["原文"]}')
        elif len(q)<10 and q!=t and q!=t.split('」へ:',1)[-1]: err.append(f'{w}: 根拠の原文が短い(10字以上): {g["原文"]}')
    def keys(o,need,opt,w):
        x=set(o)-need-opt; m=need-set(o)
        if x: err.append(f'{w}: 書けない項目 {"、".join(sorted(x))}')
        if m: err.append(f'{w}: 足りない項目 {"、".join(sorted(m))}')
    keys(D,{'題','行','章'}|({'尋ねた項目'} if Q else set()),{'ほかに決めたこと','尋ねた項目'},'全体'); A,bad,_=assign(D,EV); err+=bad
    if size(D.get('題',''))>40 or not D.get('題'): err.append(f'題が{size(D.get("題","")):g}字(1〜40)')
    if re.search(r'\d{1,2}[::]\d{2}|あなた',D.get('題','')): err.append('題に時刻か「あなた」がある')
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
            if ask: err.append(f'{v}: {z["id"]} は「{ask[0]}」と、人間に判断を求めている。終わりにせず、今 の 待ち にする')
            keys(z,{'id','種類','根拠'},set(),v); proof(z.get('根拠'),v); i=z.get('id')
            if i in E and [h for h in A if A[h]==n and order[h]>order[i]]: err.append(f'{v}: {i} より後の発言がこの行にある')
            if z.get('種類') not in('完了','中止','変更'): err.append(v+': 種類は 完了・中止・変更')
            if i not in E or i[0]=='S': err.append(f'{v}: {i} は使えない')
            elif last and order[i]<order[last]: err.append(v+': 最後の出来事より前')
            elif last==i and (z.get('種類')=='変更' or L[-1].get('種類')!='選択'): err.append(f'{v}: {i} は、同じ行の出来事にもある。終わりに使えるのは、選択で終わったときだけ')
            if z.get('種類')=='変更': ends.setdefault(i,[0,0])[0]+=1
        a=r.get('今')
        if a:
            v=w+' 今'; keys(a,{'id','名前'},{'待ち','根拠','ほかの待ち','再開'},v); name(a.get('名前'),v); i=a.get('id')
            if i not in E or E[i]['kind']!='今の状態': err.append(f'{v}: {i} は今の状態でない')
            elif T(i)<max(T(x) for x in E if E[x]['kind']!='今の状態'): err.append(v+': 最後の出来事より前に確かめた状態')
            if E.get(i,{}).get('who')!='GitHub' and not E.get(i,{}).get('alive') and (a.get('名前') or '').endswith('中'): err.append(f'{v}: {i} は止まっている。名前を「〜中」にせず、何を待っているか、どこまで終わったかを書く')
            for x in [a] if '待ち' in a else []:
                if re.search(r'渡す|送る',x.get('名前') or '') and not re.search(r'[へに]',x['名前']): err.append(f'{v}: 「{x["名前"]}」に、渡す相手を書く')
                if not ACT.search(x.get('名前') or ''): err.append(f'{v}: 「{x.get("名前")}」は、人間がする動作で書く(「顧客へレポートを送る」「PRのレビュー」)')
            S=E.get(i,{}); q=re.search(TURN,S.get('text','')) if S.get('who')!='GitHub' and not S.get('alive') and '待ち' not in a else None
            if q and not any(A[h]==n and E[h]['t']>(S.get('last') or S['t']) for h in A): err.append(f'{v}: {i} の最後の返答は「{q[0]}」と、人間に判断を求めている。待ち と 根拠 を書く')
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
                q=v+' ほかの待ち'; keys(x,{'id','名前','根拠'},set(),q); name(x.get('名前'),q); proof(x.get('根拠'),q); j=x.get('id')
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
        w='ほかに決めたこと'; keys(x,{'id','名前','根拠'},set(),w); proof(x.get('根拠'),w); i=x.get('id'); k=len(names); name(x.get('名前'),w); del names[k:]
        if i not in E or i[0]!='H' and E[i]['kind']!='渡した先への発言': err.append(f'{w}: {i} は人間の発言でない'); continue
        if any(x.get('名前') in v for v in pickd.values()): err.append(f'{w}: 「{x.get("名前")}」は、行の 選択 にもある')
        pickd.setdefault(i,set()).add(x.get('名前'))
    if [order.get(x.get('id'),0) for x in M]!=sorted(order.get(x.get('id'),0) for x in M): err.append('ほかに決めたこと が時刻の順でない')
    wait={}
    for r in R:
        a=r.get('今') or {}
        for x in ([a] if '待ち' in a else [])+(a.get('ほかの待ち') or []): wait.setdefault(x.get('名前'),set()).add((E.get(x.get('id')) or {}).get('pane') or (E.get(x.get('id')) or {}).get('who'))
    K=D.get('尋ねた項目') or {}; miss=[i for i in Q if i not in K]
    if miss: err.append('尋ねた項目: 書かれていないものがある: '+'、'.join(f'{i}「{head(Q[i]["text"])[:30]}」' for i in miss))
    for i,k in K.items():
        w=f'尋ねた項目 {i}'
        if i not in Q: err.append(f'{w}: 一覧に無い'); continue
        q=Q[i]; t0=datetime.datetime.fromisoformat(q['t'])
        if not isinstance(k,dict) or len({'答え','待ち','不要'}&set(k))!=1 or set(k)-{'答え','待ち','不要','図'} or('図' in k and '答え' not in k): err.append(f'{w}: 答え(と 図)、待ち、不要 のどれか1つで書く'); continue
        if '答え' in k:
            h=k['答え']; e=E.get(h) or {}
            if h[:1]!='H' and e.get('kind')!='渡した先への発言': err.append(f'{w}: 答え {h} は人間の発言でない'); continue
            if q.get('ans') and h!=q['ans']: err.append(f'{w}: 答え は {q["ans"]}')
            if not q.get('ans') and T(h)<t0: err.append(f'{w}: 答え {h} は、尋ねた {q["t"][11:16]} より前にある')
            if k.get('図') and k['図'] not in pickd.get(h,()): err.append(f'{w}: 図「{k["図"]}」が、{h} の 選択 にも ほかに決めたこと にも無い')
        elif '待ち' in k:
            if k['待ち'] not in wait: err.append(f'{w}: 待ち「{k["待ち"]}」が、今 にも ほかの待ち にも無い')
        else:
            proof(k['不要'],w+' 不要'); j=(k['不要'] if isinstance(k['不要'],dict) else {}).get('id')
            if j in E and j[0]!='S' and T(j)<t0: err.append(f'{w}: 不要 の根拠 {j} が、尋ねた {q["t"][11:16]} より前にある')
    if marks>9: err.append(f'名前の付く出来事が{marks}個(上限9)')
    if sum(map(size,names))>150: err.append(f'名前の合計が{sum(map(size,names)):g}字(上限150)')
    C=D.get('章') or []; big=[]; hs=[e['id'] for e in EV['events'] if e['id'][0]=='H']; pick={o.get('id') for r in R for o in r.get('出来事') or [] if o.get('種類')=='選択'}
    if not 1<=len(C)<=5: err.append(f'章が{len(C)}個(1〜5)')
    for n,x in enumerate(C):
        w=f'{n+1}章'; on=n==len(C)-1 and any('今' in r for r in R); keys(x,{'始まり','主な行','目的'}|(set() if on else {'結果'}),{'決め手'},w); s=x.get('始まり'); nx=C[n+1].get('始まり') if n+1<len(C) else None
        if s not in hs: err.append(f'{w}: 始まり {s} は人間の発言でない'); continue
        if n==0 and s!=hs[0]: err.append(f'1章の始まりは {hs[0]}')
        if nx in hs and order[nx]<=order[s]: err.append(f'{w}: 章が時刻の順でない')
        if x.get('主な行') not in {r.get('名前') for r in R}: err.append(f'{w}: 主な行「{x.get("主な行")}」が無い')
        k=x.get('決め手')
        if k is not None and (k not in pick or order[k]<order[s] or (nx in hs and order[k]>=order[nx])): err.append(f'{w}: 決め手 {k} は、この章の中の選択でない')
        for v,t in(('目的',x.get('目的')),('結果',(x.get('結果') or {}).get('名前'))):
            if t is None: continue
            big.append(t)
            if size(t)>14 or not t: err.append(f'{w}: {v}が{size(t):g}字(1〜14): {t}')
        if '結果' in x: proof(x['結果'].get('根拠'),w+' 結果')
    if sum(map(size,big))>150: err.append(f'章の目的と結果の合計が{sum(map(size,big)):g}字(上限150)')
    return err
if __name__=='__main__':
    x=check(load(open(sys.argv[1]).read()),json.load(open(sys.argv[2]))); print('\n'.join(x) or '書式の検査 ok'); sys.exit(bool(x))
