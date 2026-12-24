"""AI の返答から、人間に尋ねた項目を抜き出す。抜き出すのは、「してほしいこと」などの見出しの下の番号付きの項目と、返答の末尾の質問である。"""
import re
HEAD=re.compile(r'^\s*(?:#{1,6}\s*|\*\*)[^\n]{0,24}?(?:してほしい|して欲しい|決めて|確認させて|判断して|選んで|お願い|見てほしい|答えて|頼みたい|ご判断|確認したい|教えて|Your call|[Dd]ecision|[Nn]eed from you)[^\n]{0,40}$',re.M)
END=re.compile(r'(?:ですか|ますか|でしょうか|ませんか|教えてください|決めてください|選んでください|お願いします|指示をください)[?？。]?\s*$')
# 1つの項目の説明に付く小見出し。「- **推奨**: …」「- **理由**: …」が並ぶときは、項目が並んでいるのではなく、1つの項目の説明である
PART=re.compile(r'^\*\*[^*\n(（]{0,14}(?:推奨|理由|問題|内容|背景|現状|手順|制約|歯止め|影響|根拠|話か|なるか|止まる作業|頼むのか|なること)[^*\n]{0,6}\*\*')
plain=lambda s:re.sub(r'\s+',' ',re.sub(r'\[([^\]]*)\]\([^)]*\)',r'\1',re.sub(r'[*`]','',s))).strip()
def grams(s): s=re.sub(r'[\s、。,.()()「」:：・#]','',plain(s)).lower(); return {s[i:i+2] for i in range(len(s)-1)}
def like(a,b):
    """短いほうの2文字の並びのうち、長いほうにもある割合"""
    a,b=grams(a),grams(b); a,b=(a,b) if len(a)<=len(b) else (b,a); return len(a&b)/len(a) if len(a)>4 else 0
def asks(t):
    out=[]
    for m in HEAD.finditer(t):
        b=t[m.end():]; z=re.search(r'^\s{0,1}#{1,4}\s|^\s*---+\s*$|^\*\*[^*\n]{1,40}\*\*[^\n]{0,3}$',b,re.M); b=b[:z.start()] if z else b
        P=re.split(r'^ {0,1}\d+[.)]\s+',b,flags=re.M)
        if len(P)<2:
            P=re.split(r'^[-*]\s+(?=\*\*)',b,flags=re.M)
            if len(P)>2 and sum(bool(PART.match(x)) for x in P[1:])*2>=len(P)-1: P=['',plain(m[0]).lstrip('# ')+': '+b.strip().lstrip('-* ')]
        if len(P)>2 or len(P)==2 and P[0].strip()=='' : I=P[1:]
        else: I=[] if not b.strip() or re.match(r'\s*[-*]?\s*(?:なし|ありません|特にありません|None)',b) else [b.strip()]
        for x in I:
            r=re.search(r'(?:推奨|おすすめ)\**(?:は、|[:：])\s*\**\s*([^\n]+)',x); h=plain(x.split('\n')[0])[:100]; out.append(h+(f' (推奨: {plain(r[1])[:60]})' if r and plain(r[1])[:20] not in h else ''))
    last=[p for p in re.split(r'\n\s*\n',t.strip()) if p.strip()]; z=plain(last[-1]) if last else ''
    if END.search(z) and not re.match(r'(?:\d+[.)]|[-*#])\s',last[-1].strip()):
        z=z[-140:]
        if not any(like(z,x)>=.5 for x in out): out.append(z)
    return out
def head(s): return s.split(' (推奨: ')[0]
def collect(R,H):
    """R は返答の (時刻, 相手, 本文)、H は人間の発言の (時刻, 相手)。同じ相手が尋ね直したら、あとのものだけを残す。間に人間の発言があれば、ほぼ同じ文のときだけまとめる"""
    L=[dict(t=t,by=by,text=x) for t,by,s in sorted(R,key=lambda r:r[0]) for x in asks(s)]
    again=lambda q,p:p['by']==q['by'] and p['t']>q['t'] and like(head(p['text']),head(q['text']))>=(.8 if any(b==q['by'] and q['t']<t<=p['t'] for t,b in H) else .55)
    return [q for i,q in enumerate(L) if not any(again(q,p) for p in L[i+1:])]
if __name__=='__main__':
    import json,sys
    for x in sys.argv[1:]:
        d=json.load(open(x+'.json')); L=collect([(e['t'],e.get('pane') or 0,e['text']) for e in d['events'] if e['kind'] in('返答','渡した先の返答')],[(e['t'],0) for e in d['events'] if e['kind']=='発言']); print('##',x,'発言',sum(e['id'][0]=='H' for e in d['events']),'尋ねた項目',len(L))
        if len(sys.argv)<6: print(*[f"  {q['t'][5:16]} {q['by']} {q['text']}" for q in L],sep='\n')
