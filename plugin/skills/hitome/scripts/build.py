"""検査に合格したデータだけを page.html に埋め込む。引数: 出力フォルダ、data.json と events.json の組(複数可)。
時刻、主体、人間の発言の原文は events.json から入れる。AI の返答の本文は入れない。"""
import datetime,json,os,re,sys
from check import assign,check,handed,number,related,soft,unseen
DRAW=os.environ.get('DRAW_ONLY') # 描画の検査だけのときは、書式に合わない古いデータも描く
D=os.path.dirname(os.path.abspath(__file__))
def pr(e):
    """今の状態が PR のとき、「PR #12 は Draft」の形にする"""
    m=re.match(r'(PR #\d+)「.*」は (.+)$',e['text'],re.S); return f'{m[1]} は {m[2]}' if e['who']=='GitHub' and m else None
T=datetime.datetime.fromisoformat
def lane(EV,HD,row,mine,stop,dense,start):
    """行の線の担当と、止まっていた時間を、記録から計算する。渡した先は、記録にある1回ごとの作業の区間(渡した先で人間が直接話したものも含む)、
    このセッションは、この行の発言から、次の人間の発言までの最後の返答までを、作業の区間とする。途中でこの行の作業を渡したら、渡した時刻で終わる。両方が作業していれば、別のペインを採る。
    止まっていた時間は、1時間以上のもの、別のペインが返したあとの3分以上のもの、最後から今までのものを出す。返すのは (時刻, 種類, 主体, 返答を終えたか, 最後か)"""
    ev=EV['events']; E={e['id']:e for e in ev}; far=T(EV['checked']); G=[(T(E[i]['t']),E[i].get('pane'),i) for i in HD]; W=[]; done={}
    for p in {g[1] for g in G if HD[g[2]]==row}:
        S=next((e for e in ev if e['kind']=='今の状態' and e.get('pane')==p and p is not None),{}); done[p]=S.get('done',True); mineG=sorted(g for g in G if g[1]==p); X=[(T(a),T(b)) for a,b in S.get('spans') or []]
        if not X: X=[(t,next((T(e['t']) for e in ev if e['kind']=='渡した先の返答' and e.get('pane')==p and T(e['t'])>t),far)) for t,_,_ in mineG]
        used=set()
        for k,(a,b) in enumerate(X):
            g=[x for x in mineG if (x[0]-a).total_seconds()<90]; g=g[-1] if g else mineG[0]
            if HD[g[2]]!=row: continue
            if g[2] not in used and abs((a-g[0]).total_seconds())<240: a=g[0]; used.add(g[2])
            W.append((a,far if S.get('alive') and k==len(X)-1 else b,2,p))
    me=next((e for e in ev if e['kind']=='今の状態' and e['who']=='このセッション'),{})
    for h in mine:
        t=T(E[h]['t']); nx=next((T(e['t']) for e in ev if e['kind']=='発言' and T(e['t'])>t),far); R=[T(e['t']) for e in ev if e['kind']=='返答' and T(e['t'])>=t]; r=max([x for x in R if x<nx],default=R[0] if R else None)
        cut=[g[0] for g in G if HD[g[2]]==row and g[0]>=t and(r is None or g[0]<r)]; r=min(cut) if cut else r; W.append((t,r or (far if me.get('alive') else max(t,T(me['last']) if me.get('last') else t)),1,None))
    if not W: return []
    t=T(start) # 行が、このセッションの返答(見つかった問題)から始まるときは、次の人間の発言までの最後の返答までを作業とし、そのあとは止まっていたとする
    if t<min(w[0] for w in W):
        nx=next((T(e['t']) for e in ev if e['kind']=='発言' and T(e['t'])>t),far); W.append((t,min([max([T(e['t']) for e in ev if e['kind']=='返答' and t<=T(e['t'])<nx],default=t)]+[w[0] for w in W]),1,None))
    pts=sorted({x for a,b,_,_ in W for x in(a,b)}); Z=[]
    for a,b in zip(pts,pts[1:]):
        if a>=stop: break
        L=[w for w in W if w[0]<=a<w[1]]; Z.append([a,min(b,stop),max((w[2] for w in L),default=0),next((w[3] for w in L if w[2]==2),None)])
    if not Z: Z=[[pts[0],pts[0],W[0][2],W[0][3]]]
    if Z[-1][1]<stop: Z.append([Z[-1][1],stop,0,None])
    out=[]; now=1; prev=None
    for k,(a,b,w,p) in enumerate(Z):
        tail=k==len(Z)-1 and stop==far
        if w==0 and not tail and (b-a).total_seconds()<(180 if prev and prev[2]==2 else 3600): continue # 別のペインが返したあとは、短い空きも止まっていたと描く。描かないと、別のペインの担当が続いて見える
        if w!=now: out.append((a,{0:'止',1:'戻す',2:'渡す'}[w],'別のペイン' if prev and prev[2]==2 else 'AI ',not prev or prev[3] is None or done.get(prev[3],True),tail and w==0))
        now=w; prev=(a,b,w,p) if w else prev
    return out
def links(o,EV):
    """番号ごとの、画面に出す文字、リンク先、説明(題と今の状態)"""
    L=[]
    for k in o.get('番号') or []:
        k=number(k,EV) or k; g=(EV.get('refs') or {}).get(k)
        if g: L.append(dict(k=g['kind'],n=k.split('/')[-1] if '/' in k else '#'+k,u=g['url'],s=' / '.join(filter(None,[g.get('title'),g.get('state')]))))
    return L
def model(d,EV):
    bad=[x for x in check(d,EV) if not soft(x)]
    if bad: print('\n'.join(bad)); (DRAW or sys.exit(1))
    E={e['id']:e for e in EV['events']}; order={e['id']:n for n,e in enumerate(EV['events'])}; A,_,_=assign(d,EV); HD=handed(d,EV); cut=lambda s:s if len(s)<=120 else s[:120]+'…'; who=lambda i:{'このセッション':'AI '}.get(E[i]['who'],E[i]['who']); R=[]
    for n,r in enumerate(d['行']):
        items=[dict(id=o['id'],n=order[o['id']],t=E[o['id']]['t'],kind=o['種類'],who=who(o['id']),name=o.get('名前',''),ref=links(o,EV),no=[x['名前'] for x in o.get('選ばなかった案',[])],void=(o.get('覆した発言') or {}).get('id')) for o in r['出来事']]
        mine=[h for h in A if A[h]==n or h in related(r)]; given=[i for i in HD if HD[i]==n]; given.sort(key=order.get); first=min(mine+given+[o['id'] for o in items],key=order.get); add=lambda i,k:dict(id=i,n=order[i],t=E[i]['t'],kind=k,who=who(i),name='',no=[],void=None)
        if first not in {o['id'] for o in items}: items.insert(0,add(first,'始' if first in given else '依頼'))
        z=r.get('終わり'); a=r.get('今'); seen={T(o['t']) for o in items}|{T(E[h]['t']) for h in mine}
        for t,k,w,ok,tail in lane(EV,HD,n,mine,T(E[z['id']]['t']) if z else T(EV['checked']),sum(e['id'][0]=='H' for e in EV['events'])>15,E[first]['t']):
            # 図の位置は、時刻の順に決める。すぐ前に時刻の出ている出来事があるときは、時刻を書かない
            q=max((m for m,e in enumerate(EV['events']) if e['kind']!='今の状態' and T(e['t'])<=t),default=0); e0=T(EV['events'][q]['t']); e1=next((T(e['t']) for e in EV['events'][q+1:] if T(e['t'])>t),T(EV['checked'])+datetime.timedelta(seconds=1)); at=q if e0==t else q+.1+.8*(t-e0)/(e1-e0)
            if e0==t and k!='止': at=next((m for m,e in enumerate(EV['events']) if T(e['t'])==t and(e['id'] in mine or HD.get(e['id'])==n)),q)
            at=max([at]+[o['n']+.001 for o in items if o['id'][0]=='T'])
            items.append(dict(id=f'T{at}',n=at,t=t.isoformat(timespec='seconds'),kind=k,who=w,name='',no=[],void=None,near=any(0<=(t-x).total_seconds()<120 for x in seen),done=ok,tail=tail)); seen.add(t)
        items.sort(key=lambda o:o['n'])
        R.append(dict(name=r['名前'],items=items,end=dict(id=z['id'],n=order[z['id']],t=E[z['id']]['t'],kind=z['種類'],who=E[z['id']]['who'],by=E[z['id']].get('by'),ref=links(z,EV)) if z else None,
            now=dict(who=E[a['id']]['who'],name=a['名前'],ask='待ち' in a,go=bool(a.get('再開')),ref=links(a,EV),wait=[dict(name=x['名前'],ref=links(x,EV)) for x in a.get('ほかの待ち',[])],pr=pr(E[a['id']]),alive=E[a['id']].get('alive',False),last=E[a['id']].get('last')) if a else None))
    said=[dict(id=e['id'],n=order[e['id']],t=e['t'],text=cut((e.get('said') or e['text']).replace(os.path.expanduser('~'),'~')),row=A[e['id']]) for e in EV['events'] if e['id'][0]=='H']
    word=d['題']+' '.join(q['text'] for q in said); near={k:links({'番号':[k]},EV)[0] for k in EV.get('refs') or {} if k.isdigit() and '#'+k in word}
    return dict(title=d['題'],links=near,also=[dict(id=x['id'],t=E[x['id']]['t'],name=x['名前'],ref=links(x,EV)) for x in d.get('ほかに決めたこと') or []],rest=len(unseen(d,EV)),rows=R,now=EV['checked'],said=said)
def page(models,out):
    js=json.dumps(models,ensure_ascii=False).replace('<','\\u003c'); os.makedirs(out,exist_ok=True); open(out+'/index.html','w').write(open(D+'/page.html').read().replace('/*DATA*/',js))
if __name__=='__main__':
    a=sys.argv[2:]; page([model(json.load(open(x)),json.load(open(y))) for x,y in zip(a[::2],a[1::2])],sys.argv[1]); print('作成',sys.argv[1])
