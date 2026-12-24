"""セッションの記録から出来事を取り出し、渡した先の今の状態を確かめて、events.json を作る。読み取りだけを行う。
引数: セッション ID の先頭、出力 JSON、--until 2026-12-23T13:31:50(この時刻までの出来事だけを使う)、--asof(今の状態も --until の時刻のものに戻す)、--offline(gh と herdr-core に問い合わせない)
時刻と主体はここで決まり、画面までそのまま渡る。AI には書かせない。"""
import argparse,datetime,glob,json,os,re,shutil,subprocess,sys
from ask import collect
HC=shutil.which('herdr-core') or os.path.expanduser('~/.local/bin/herdr-core'); ROOT=os.path.realpath(os.path.join(os.environ.get('CLAUDE_CONFIG_DIR') or os.path.expanduser('~/.claude'),'projects')); OUT=os.path.expanduser('~/.cache/hitome'); HEADS=OUT+'/heads.json'; NONE=OUT+'/no-heads.json'
at=lambda s:datetime.datetime.fromisoformat(s.replace('Z','+00:00')).astimezone()
when=lambda t:f'{t.month}/{t.day} {t:%H:%M}'
def run(*c):
    """gh や herdr-core が入っていない環境では、失敗した結果を返す"""
    try: return subprocess.run(c,capture_output=True,text=True)
    except OSError: return subprocess.CompletedProcess(c,127,'','')
def txt(c): return c if isinstance(c,str) else '\n'.join(x.get('text','') for x in(c or []) if isinstance(x,dict) and x.get('type')=='text')
def rows(f):
    for l in open(f,encoding='utf-8',errors='replace'):
        if '"timestamp"' not in l: continue
        try: d=json.loads(l)
        except ValueError: continue
        if d.get('timestamp') and not(d.get('isSidechain') or d.get('isMeta') or d.get('isCompactSummary')): yield at(d['timestamp']),d
PASTE=re.compile(r'<pasted_content[^>]*>.*?</pasted_content[^>]*>',re.S)
clean=lambda s:re.sub(r'\n{3,}','\n\n',PASTE.sub('[貼付]',s)).strip()
def command(s):
    """/名前 で起動した発言は、タグを外して打った形に戻す"""
    n=re.search(r'<command-name>(.*?)</command-name>',s,re.S); a=re.search(r'<command-args>(.*?)</command-args>',s,re.S)
    return (n[1].strip()+' '+(a[1].strip() if a else '')).strip() if n else s
def said(d):
    """人間か別のセッションの発言なら本文を返す。AI の作業中に送った発言は attachment の側にある"""
    a=d.get('attachment') or {}
    if d.get('type')=='user':
        o=d.get('origin'); s=txt(d['message']['content']) # origin が無く、turnOrigin だけが付く記録もある
        if isinstance(o,dict) and o.get('kind')=='human' or not o and d.get('turnOrigin')=='human' and s.strip() and not s.startswith(('<local-command','<bash-')): return s
    if d.get('type')=='attachment' and a.get('type')=='queued_command' and isinstance(a.get('origin'),dict) and a['origin'].get('kind')=='human': return txt(a.get('prompt'))
def own(R):
    """/hitome の起動と、それだけに答えた返答は、作業の経緯ではないので除く。AI の作業中に起動したときは、作業の続きを残す"""
    out=[]; idle=True; mute=False
    for r in R:
        d=r[2]; s=said(d)
        if s is not None:
            if re.match(r'/hitome\b',command(s).strip()): mute=idle; continue
            mute=idle=False
        elif mute: continue
        elif d.get('type')=='assistant':
            idle=d['message'].get('stop_reason')=='end_turn'
            if idle and '/.cache/hitome/' in txt(d['message'].get('content')): continue
        out.append(r)
    return out
def first(f):
    """記録の最初の人間の発言。無ければ、それまでに読んだ行の数を返す"""
    n=0
    for l in open(f,encoding='utf-8',errors='replace'):
        if '"timestamp"' in l: n+=1
        if n>400: break
        if '"human"' not in l: continue # said() が発言と見る記録は、必ずこの語を含む
        try: d=json.loads(l)
        except ValueError: continue
        if not d.get('timestamp') or d.get('isSidechain') or d.get('isMeta') or d.get('isCompactSummary'): continue
        s=said(d)
        if s: return [at(d['timestamp']).isoformat(),d.get('cwd') or '',s.strip()[:600]]
    return n
def cached(p):
    try: return json.load(open(p))
    except (OSError,ValueError): return {}
def heads(since):
    """since より後に書かれた記録の、最初の発言の時刻、作業フォルダ、本文。1度読んだ先頭は変わらないので控えておく。
    発言の無い記録(claude -p など)も、毎回読み直さないように NONE へ控える。値は、これ以上読まなくてよければ -1、途中までなら、そのときの大きさ"""
    H=cached(HEADS); N=cached(NONE); h,n=len(H),dict(N)
    for d in os.scandir(ROOT):
        if not d.is_dir(): continue
        for e in os.scandir(d.path):
            if not e.name.endswith('.jsonl') or e.path in H or N.get(e.path)==-1: continue
            z=e.stat()
            if z.st_mtime<since or N.get(e.path)==z.st_size: continue
            r=first(e.path)
            if isinstance(r,list): H[e.path]=r; N.pop(e.path,None)
            else: N[e.path]=-1 if r>400 else z.st_size
    for p,x,old in((HEADS,H,len(H)==h),(NONE,N,N==n)):
        if not old: tmp=p+str(os.getpid()); json.dump(x,open(tmp,'w'),ensure_ascii=False); os.replace(tmp,p)
    return H
SEND=re.compile(r'(?:herdr-core|\bhc)\s+(run|send)\s+(?!--help|-h\b)|herdr-app\s+do\s+(tab\.new|pane\.split)\s+(?!--help)')
def sent(c):
    """実行される起動か送信のコマンドを採る。依頼文の中に書かれた「herdr-core send …」を、実行したものと取り違えないように、引用符の外にあるものを先に見る"""
    q=''; k=0; ins=set()
    while k<len(c):
        x=c[k]
        if x=='\\' and q!="'": ins.update({k,k+1}); k+=2; continue
        if q: ins.add(k); q='' if x==q else q
        elif x in '"\'': q=x
        k+=1
    L=list(SEND.finditer(c)); return next((g for g in L if g.start() not in ins),L[0] if L else None)
HERE=re.compile(r"<<-?\s*'?\"?(\w+)'?\"?.*?\n(.*?)\n\s*\1\b",re.S)
def mask(c): return HERE.sub(lambda m:m[0] if 'json.dumps' in m[2] and 'claude' in m[2] else ' ',c) # ヒアドキュメントの本文は、起動の引数を作るものだけ残す
def title(c):
    """起動の引数の --name のうち、変数を含まない最後のもの"""
    N=[a or b or q for a,b,q in re.findall(r'''--name(?:\\?["'],\s*|\s+)(?:\\?"([^"\\]+)\\?"|'([^']+)'|([^\s"'\\]+))''',c)]
    N=[x for x in N if '$' not in x and not x.startswith('-')]; return N[-1] if N else ''
CLAUDE=re.compile(r'''(?<!\.)claude(?=["'\s,;)\\]|$)|tab\.new\s+"?\$''') # .claude/worktrees のようなパスは除く
flat=lambda s:re.sub(r'[\s\\"]+','',s)
REF=re.compile(r'github\.com/([\w.-]+/[\w.-]+)/(?:pull|issues)/(\d{1,6})|(?<![\w/.-])([\w.-]+/[\w.-]+)(?:#|\s?の\s?(?:PR|Issue)\s?#)(\d{1,6})\b|(?:\bPR|\b[Ii]ssues?|プルリクエスト)\s*#?(\d{1,6})\b|(?<![\w&/#])#(\d{1,6})\b')
def refs(s,repo,base):
    """本文に出てくる PR と Issue。base のリポジトリのものは「680」、ほかは「owner/repo#12」と書く"""
    out=[]
    for m in REF.finditer(s):
        r,n=(m[1],m[2]) if m[2] else (m[3],m[4]) if m[4] else (repo,m[5] or m[6])
        if m[4] and 'の' in m[0] and r.split('/')[0]!=(base or '').split('/')[0]: r=repo # 「docs/sdd の PR #12」の前半は、リポジトリではなくパス
        out.append(str(int(n)) if not r or r==base else f'{r}#{int(n)}')
    return list(dict.fromkeys(out))
def origin(cwd,seen={}):
    """作業フォルダの GitHub リポジトリ(owner/repo)。分からなければ None。渡した先の数だけ git を起動すると遅いので、設定ファイルを直接読む"""
    if cwd in seen: return seen[cwd]
    seen[cwd]=None; d=cwd
    while d and not os.path.exists(d+'/.git') and d!='/': d=os.path.dirname(d)
    try:
        g=d+'/.git'
        if os.path.isfile(g): g=os.path.join(d,open(g).read().split('gitdir:',1)[1].strip()) # 追加の作業ツリー
        if os.path.exists(g+'/commondir'): g=os.path.join(g,open(g+'/commondir').read().strip())
        m=re.search(r'\[remote "origin"\][^\[]*?url\s*=\s*\S*?github\.com[:/]([\w.-]+/[\w.-]+?)(?:\.git)?/?\s',open(g+'/config').read()+'\n'); seen[cwd]=m and m[1]
    except (OSError,IndexError): pass
    return seen[cwd]
Q1='{__typename ...on PullRequest{number title state isDraft mergedAt closedAt createdAt mergedBy{__typename login}} ...on Issue{number title state closedAt createdAt}}'
def github(K,base):
    """番号の今の情報を、1回の問い合わせでまとめて取る。無い番号は返らない。gh が使えなければ空"""
    R={}
    for k in K: r,_,n=k.rpartition('#'); r=r or base; (R.setdefault(r,[]).append((k,n)) if r else 0)
    if not R: return {},None
    L=[(r,k,n) for r in R for k,n in R[r]]; body=' '.join(f'r{i}:repository(owner:{json.dumps(r.split("/")[0])},name:{json.dumps(r.split("/")[1])}){{'+' '.join(f'n{n}:issueOrPullRequest(number:{n}){Q1}' for _,n in R[r])+'}' for i,r in enumerate(R))
    try: g=(json.loads(run('gh','api','graphql','-f','query={viewer{login} '+body+'}').stdout or '{}').get('data') or {}) # 無い番号があると終了コードは 1 になるが、残りの番号の結果は出る
    except ValueError: g={}
    I={r:i for i,r in enumerate(R)}; return {k:v for r,k,n in L if (v:=((g.get(f'r{I[r]}') or {}).get(f'n{n}')))},(g.get('viewer') or {}).get('login')
def draft(r,k,t,g):
    """時刻 t のときに PR が Draft だったか。切り替えの記録から戻す"""
    r=run('gh','api',f'repos/{r}/issues/{k}/timeline','--paginate','--jq','.[]|select(.event=="ready_for_review" or .event=="convert_to_draft")|[.event,.created_at]|@tsv')
    L=[(at(b),a) for a,b in(l.split('\t') for l in r.stdout.splitlines())]; L.sort(); old=[a for z,a in L if z<=t]
    return old[-1]=='convert_to_draft' if old else L[0][1]=='ready_for_review' if L else g['isDraft']
def account(m,me):
    """マージしたアカウント。GitHub の記録では、本人の操作と、本人の認証情報を使った AI の操作を区別できないので、アカウントとして書く"""
    return None if not m or not me else 'bot' if m.get('__typename')=='Bot' else '自分のアカウント' if m.get('login')==me else 'ほかの人のアカウント'
def extract(sid,until=None,offline=False,asof=False):
    F=glob.glob(f'{ROOT}/*/{sid}*.jsonl')
    if len(F)!=1: sys.exit(f'セッション {sid} の記録が {ROOT} に{"複数ある" if F else "無い"}')
    until=datetime.datetime.fromisoformat(until).astimezone() if until else None
    E=[]; use={}; res={}; n=dict(発言=0,回答=0,再送=0); end=None
    def add(t,who,kind,text,**k): E.append(dict(t=t,who=who,kind=kind,text=text,**k))
    R=own(sorted(((t,i,d) for i,(t,d) in enumerate(rows(F[0]))),key=lambda x:x[:2])); recent={}; last_kind=''
    if asof: R=[x for x in R if x[0]<=until]
    cwd=next((d['cwd'] for _,_,d in reversed(R) if d.get('cwd') and os.path.isdir(d['cwd'])),'')
    for t,_,d in R: # 今の状態は、asof でなければ、until に関係なく、記録の本当の最後から決める
        if said(d) is not None: last_kind='発言'; end=t
        elif d.get('type')=='assistant': last_kind='返答' if d['message'].get('stop_reason')=='end_turn' else '作業'; end=t
        elif d.get('type')=='user': end=t
    for t,_,d in R:
        if until and t>until: break
        s=said(d)
        if s is not None:
            s=clean(command(s))
            if s.startswith('<hc from='): add(t,'別のセッション','受信',re.sub(r'</?hc[^>]*>','',s))
            elif s and s in recent and (t-recent[s]).total_seconds()<300: n['再送']+=1
            elif s: recent[s]=t; n['発言']+=1; add(t,'人間','発言',s)
            continue
        if d.get('type')=='user':
            c=d['message']['content']; s=txt(c)
            if s.startswith('[Request interrupted by user'): add(t,'人間','中断','AI の作業を途中で止めた')
            for x in c if isinstance(c,list) else []:
                if not isinstance(x,dict) or x.get('type')!='tool_result': continue
                r=txt(x.get('content')); res[x['tool_use_id']]=r; q=d.get('toolUseResult')
                if use.get(x['tool_use_id'])=='AskUserQuestion' and isinstance(q,dict) and q.get('answers'):
                    L=[]
                    for u in q.get('questions') or []:
                        a=q['answers'].get(u['question']); a=', '.join(a) if isinstance(a,list) else str(a or '回答なし'); o=[p['label'] for p in u.get('options',[]) if p['label'] not in a]
                        L.append(f'質問「{u["question"]}」に「{a}」と答えた。'+('ほかの選択肢: '+'、'.join(f'「{p}」' for p in o) if o else ''))
                    n['回答']+=1; add(t,'人間','発言','\n'.join(L),said='、'.join(', '.join(a) if isinstance(a,list) else str(a) for a in q['answers'].values()))
        elif d.get('type')=='assistant':
            m=d['message']; s=txt(m.get('content')).strip()
            if s: add(t,'このセッション','返答' if m.get('stop_reason')=='end_turn' else '途中の報告',s)
            for x in m.get('content') or []:
                if not isinstance(x,dict) or x.get('type')!='tool_use': continue
                use[x['id']]=x['name']; c=x['input'].get('command','') if x['name']=='Bash' else ''
                if not c: continue
                g=sent(HERE.sub(' ',c))
                if g: add(t,'このセッション','渡す',mask(c),use=x['id'],verb=g[1] or g[2])
                for w in re.findall(r'(?:^|[;&|\n])\s*(gh pr (?:create|ready|merge)[^\n|;&]*)',HERE.sub('',c)): add(t,'このセッション','操作',w.strip()[:120])
    if not E: return None
    H={f:(at(t),w,s) for f,(t,w,s) in (heads(min(e['t'] for e in E if e['kind']=='渡す').timestamp()).items() if any(e['kind']=='渡す' for e in E) else [])}; panes=[]; keep=[]
    for e in E:
        if e['kind']!='渡す': keep.append(e); continue
        r=res.get(e.pop('use'),''); v=e.pop('verb'); c=e['text']; term=list(dict.fromkeys(x for m in re.findall(r'"address"\s*:\s*"(t[0-9a-z]+)"|"terminal"\s*:\s*"(t[0-9a-z]+)"|^(t[0-9a-z]{2,4}) [\w-]+(?: live)?$',r,re.M) for x in m if x))
        if v=='send':
            to=(re.search(r'\bsend\s+(?:--\S+\s+)*"?(t[0-9a-z]+|[\w-]+)"?',c) or [0,''])[1]; p=next((p for p in reversed(panes) if to and to in(p['term'],p['alias'])),None)
            msg=(re.search(r'\bsend\s+(?:--\S+\s+)*\S+\s+"(.*?)"(?:\s+--|\s*[;&|\n]|$)',c,re.S) or [0,''])[1]
            if '"finished"' in r: e.update(kind='途中の報告',text='渡した先へ追加の依頼を送ろうとしたが、相手は終了していた'); keep.append(e); continue
            if not p: continue # 自分が起動していない相手への送信は、このセッションの作業の受け渡しではない
            e.update(pane=p['n'],text=f'既に渡したペイン「{p["name"]}」へ: '+(msg or '追加の依頼')); keep.append(e); continue
        if not CLAUDE.search(c): continue # claude 以外の起動(サーバーやログの表示)
        if not term and re.search(r'error|usage:',re.sub(r'"error"\s*:\s*null','',r),re.I): continue
        # 依頼文の一致を先に見る。変数やファイルで渡したときは本文が一致しないので、直後に同じフォルダで始まったものを採る
        k=flat(c); near=sorted((t,f) for f,(t,cwd,s) in H.items() if f!=F[0] and -2<=(t-e['t']).total_seconds()<240 and f not in [p['file'] for p in panes])
        same=[f for t,f in near if (z:=flat(H[f][2])) and (z[:30] in k or (len(z)>30 and z[-30:] in k))]
        cwds=re.findall(r'--(?:cwd|folder)\s+"?([^\s"]+)',c)+re.findall(r'"cwd":"([^"]+)"[^{}]*"parent"',r); tail=[w.split('/')[-1] for w in cwds if '$' not in w.split('/')[-1]]
        found=same or [f for t,f in near if (t-e['t']).total_seconds()<90 and H[f][1].split('/')[-1] in tail][:max(1,len(term))]
        back=re.search(r'--resume[\s",]+([0-9a-f]{8}-[0-9a-f-]{27})',c)
        if back: found=[f for f in H if back[1] in f][:1]
        if not found and near and (near[0][0]-e['t']).total_seconds()<20: found=[near[0][1]]
        many=len(term) or max(1,len(same)) # 同じ依頼文を続けて送ることがあるので、起動した数だけ採る
        for i in range(many):
            f=found[i] if i<len(found) else None; name=title(c) if many<2 else ''
            if f and not name:
                for l in open(f,errors='replace'):
                    if '"custom-title"' in l or '"agent-name"' in l: d=json.loads(l); name=d.get('customTitle') or d.get('agentName') or name; break
            name=name or (re.sub(r'\s+',' ',H[f][2])[:24] if f else '名前なし')
            p=dict(n=len(panes)+1,term=term[i] if i<len(term) else '',alias=(re.search(r'--name\s+([\w-]+)',c) or [0,''])[1],file=f,name=name); panes.append(p)
            keep.append(dict(e,pane=p['n'],text=f'新しいペイン「{name}」へ: '+(H[f][2] if f else '依頼の本文は記録から取り出せない')))
    E=keep; now=until if asof else datetime.datetime.now().astimezone(); S=[]; said_by=[(e['t'],0,e['text']) for e in E if e['kind']=='返答']; heard=[(e['t'],0) for e in E if e['kind']=='発言'] # 尋ねた項目を抜き出すための、返答と人間の発言。相手は、このセッションが0、別のペインはその番号
    def state(alive,done,last,who):
        if alive: return f'{who}作業中。最後の記録は {when(last)}'
        return f'{who}'+('返答を終えて止まっている。' if done else '返答の前に止まっている。')+f'最後の記録は {when(last)}'
    for p in panes:
        last=None; talk=[]; fin=turn=False; ans=None; got=[]; z=None; nxt=None; spans=[] # 渡した依頼への返答は、その依頼から次の発言までの、最後の返答
        if p['file']:
            for t,d in rows(p['file']):
                if asof and t>until: nxt=nxt or t; continue
                z=t; q=said(d)
                if q is not None:
                    if turn and ans: got.append(ans)
                    spans.append([t.isoformat(timespec='seconds')]*2)
                    if q.strip() and not q.strip().startswith(('<hc from=','<task-')) and t!=H[p['file']][0]: talk.append(t); E.append(dict(t=t,who='人間',kind='渡した先への発言',text=f'「{p["name"]}」へ: '+clean(command(q)),pane=p['n']))
                    fin=False; ans=None; turn=q.strip().startswith('<hc from=') or t==H[p['file']][0]
                elif d.get('type')=='assistant':
                    if spans: spans[-1][1]=t.isoformat(timespec='seconds')
                    s=txt(d['message'].get('content')).strip(); fin=d['message'].get('stop_reason')=='end_turn'
                    if s and fin: last=ans=(t,s); said_by.append((t,p['n'],s))
            if turn and ans and fin: got.append(ans)
        heard+=[(t,p['n']) for t in talk]
        tail=f' 最後の返答: {last[1] if len(last[1])<700 else last[1][:250]+" …(中略)… "+last[1][-400:]}' if last and fin else ''
        for t,s in got:
            if not until or t<=until: E.append(dict(t=t,who='別のペイン',kind='渡した先の返答',text=f'「{p["name"]}」: '+s,pane=p['n']))
        live=bool(asof and z and nxt and (nxt-z).total_seconds()<1800)
        if not asof and p['term'] and not offline and not fin and z and (now-z).total_seconds()<43200:
            r=run(HC,'get',p['term'],'--json').stdout
            try: g=json.loads(r); live=(g.get('status') or {}).get('state')=='working'
            except ValueError: pass
        S.append(dict(t=now,who='別のペイン',kind='今の状態',pane=p['n'],spans=spans,done=fin,alive=bool(z and not fin and(live or (now-z).total_seconds()<600)),last=(z or now).isoformat(timespec='seconds'),text=state(not fin and(live or (now-z).total_seconds()<600),fin,z,f'「{p["name"]}」は')+tail if z else f'「{p["name"]}」の状態は確かめられない。渡したのは '+when(next(e['t'] for e in E if e.get('pane')==p['n']))))
    base=origin(cwd) or origin(os.getcwd()); home={p['n']:origin(H[p['file']][1]) if p['file'] in H else None for p in panes}
    for e in E+S: e['refs']=refs(e['text'],home.get(e.get('pane')) or base,base)
    A=collect([r for r in said_by if not until or r[0]<=until],heard)
    for q in A: q['refs']=refs(q['text'],home.get(q['by']) or base,base)
    # 確かめるのは、尋ねた項目、人間の発言、操作、渡した依頼、それぞれの最後の返答に出てくる番号。途中の報告で触れただけのものは、番号だけを控える
    N={}; near={}
    late=max((e['t'] for e in E if e['kind']=='返答'),default=None)
    for e in E+S+A:
        w=e.get('kind') in(None,'発言','操作','渡す','渡した先への発言','今の状態') or e.get('kind')=='返答' and e['t']==late
        for k in e['refs']: N[k]=max(e['t'],N.get(k,e['t'])); (near.__setitem__(k,max(e['t'],near.get(k,e['t']))) if w else 0)
    near=sorted(near,key=near.get,reverse=True)[:60]; G,me=({},None) if offline else github(near,base); info={}
    word=' '.join(e['text'] for e in E+S)
    for k in sorted(N,key=N.get,reverse=True):
        g=G.get(k); r,_,n=k.rpartition('#'); r=r or base
        if g is None and G and k in near: continue # GitHub に無い番号
        kind=('PR' if g['__typename']=='PullRequest' else 'Issue') if g else 'Issue' if re.search(rf'[Ii]ssues?(?:\s*#?|/){n}\b',word) else 'PR' if re.search(rf'(?:PR\s*#?|pull/){n}\b',word) else ''
        info[k]=dict(kind=kind,url=f'https://github.com/{r}/issues/{n}' if r else '')
        if not g: continue
        if asof:
            if at(g['createdAt'])>until: del info[k]; continue
            z=g.get('mergedAt') or g.get('closedAt')
            if not z or at(z)>until: g.update(state='OPEN',mergedAt=None,closedAt=None); g['isDraft']=draft(r,n,until,g) if kind=='PR' else None
        z=g.get('mergedAt') or g.get('closedAt'); name=f'{kind} {"" if r==base else r}#{n}「{g["title"]}」'; st='マージ済み' if g.get('mergedAt') else '閉じた' if z else 'Draft' if g.get('isDraft') else 'レビュー待ち' if kind=='PR' else '未完了'
        info[k].update(title=g['title'],state=st,closed=at(z).isoformat(timespec='seconds') if z else None)
        if z and at(z)>=E[0]['t'] and(not until or at(z)<=until): E.append(dict(t=at(z),who='GitHub',kind='マージ' if g.get('mergedAt') else '閉じた',text=name+('がマージされた' if g.get('mergedAt') else 'が閉じられた'),by=account(g.get('mergedBy'),me),refs=[k]))
        elif not z: S.append(dict(t=now,who='GitHub',kind='今の状態',text=f'{name}は {st}',refs=[k]))
    E.sort(key=lambda e:e['t'])
    S.append(dict(t=now,who='このセッション',kind='今の状態',refs=[],alive=last_kind!='返答' and (now-end).total_seconds()<600,last=end.isoformat(timespec='seconds'),text=state(last_kind!='返答' and (now-end).total_seconds()<600,last_kind=='返答',end,'このセッションは')))
    c={'H':0,'S':0,'E':0}
    for e in E+S:
        k={'発言':'H','今の状態':'S'}.get(e['kind'],'E'); c[k]+=1; e['id']=k+str(c[k]); e['t']=e['t'].isoformat(timespec='seconds')
    Q=[dict(id=f'Q{i+1}',t=q['t'].isoformat(timespec='seconds'),pane=q['by'],text=q['text'],refs=q['refs']) for i,q in enumerate(A)]
    for e in E: # 選択肢の質問に答えたときは、質問ごとに1項目にする
        if e.get('said'): Q+=[dict(id=f'Q{len(Q)+1+i}',t=e['t'],pane=0,text=x[:160],refs=refs(x,base,base),ans=e['id']) for i,x in enumerate(re.split(r'\n(?=質問「)',e['text']))]
    return dict(sid=sid,refs=info,asks=Q,until=until and until.isoformat(),checked=now.isoformat(timespec='seconds'),counts=n,panes=[dict(n=p['n'],name=p['name'],found=bool(p['file']),sid=os.path.basename(p['file'])[:8] if p['file'] else '') for p in panes],events=E+S)
if __name__=='__main__':
    P=argparse.ArgumentParser(); P.add_argument('sid'); P.add_argument('out'); P.add_argument('--until'); P.add_argument('--offline',action='store_true'); P.add_argument('--asof',action='store_true',help='今の状態も --until の時刻のものにする'); A=P.parse_args()
    r=extract(A.sid,A.until,A.offline,A.asof)
    if not r: sys.exit('出来事が無い')
    json.dump(r,open(A.out,'w'),ensure_ascii=False,indent=1); print(A.sid,len(r['events']),'件',r['counts'],'渡した先',len(r['panes']),'件、見つからない',sum(not p['found'] for p in r['panes']))
