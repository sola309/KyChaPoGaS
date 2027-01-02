#!/usr/bin/env python3
"""歌詞の全曲の時刻合わせ(カラオケ用 MMS)。
  .venv-align/bin/python align_song.py <歌詞.py> <主旋律.wav> <掛け声.wav> <声ぜんぶ.wav> <出力.json>
読みの候補が複数ある語は、節ぜんぶの尤度が上がるほうを選ぶ。掛け声は 3 つの声で探して、いちばん合う所を採る。"""
import sys,json,importlib.util,numpy as np,torch,torchaudio,soundfile as sf,romkan,jaconv
from pathlib import Path
from scipy.signal import resample_poly
from transformers import AutoModelForCTC
K=Path(__file__).parent;src,lead,back,voc,out=sys.argv[1:6]
sp=importlib.util.spec_from_file_location('ly',src);Y=importlib.util.module_from_spec(sp);sp.loader.exec_module(Y)
def load(f):
    x,sr=sf.read(f);return resample_poly(x.mean(1),16000,sr).astype('float32')
X={'主旋律':load(lead),'掛け声':load(back),'声ぜんぶ':load(voc)}
M=AutoModelForCTC.from_pretrained(K/'models/mms-karaoke-ja').cuda().eval();V=json.load(open(K/'models/mms-karaoke-ja/vocab.json'));BL=29
def chunks(r):
    if '|' in r or r.isascii(): return [(c,c) for c in r.split('|')]
    mo=[]
    for c in r:
        if c in 'ゃゅょぁぃぅぇぉ': mo[-1]+=c
        else: mo.append(c)
    R=[romkan.to_roma(jaconv.hira2kata(c)).replace("'",'') if c!='っ' else None for c in mo]
    for i,q in enumerate(R):
        if q is None: R[i]=(R[i+1][0] if i+1<len(R) and R[i+1] else 't')
    return list(zip(mo,R))
_c={}
def logp(s,a,b):
    k=(s,round(a,3),round(b,3))
    if k not in _c:
        z=X[s][int(a*16000):int(b*16000)];z=(z-z.mean())/(z.std()+1e-7)
        with torch.no_grad(): _c[k]=torch.log_softmax(M(torch.tensor(z)[None].cuda()).logits.float(),-1).cpu()
    return _c[k]
def fit(s,a,b,words,slice_=None):           # words=[(表示,読み)] → 語ごとのかなと時刻, 1 字あたりの対数尤度
    if slice_:                 # 長い窓で出した確率から切り出す(短い窓だと文脈が足りない)
        lp=logp(s,*slice_);f=(slice_[1]-slice_[0])/lp.shape[1];i0,i1=int((a-slice_[0])/f),int((b-slice_[0])/f);lp=lp[:,i0:i1];a=slice_[0]+i0*f;b=slice_[0]+i1*f
    else: lp=logp(s,a,b)
    tok=[];ix=[]
    for w,(d,r) in enumerate(words):
        for k,ro in chunks(r):
            t=[V[c] for c in ro if c in V]; ix.append((w,k,ro,len(tok),len(tok)+len(t)));tok+=t
    al,sc=torchaudio.functional.forced_align(lp,torch.tensor([tok]),blank=BL);m=torchaudio.functional.merge_tokens(al[0],sc[0].exp(),blank=BL);fr=(b-a)/lp.shape[1]
    W=[dict(text=d,read=r,kana=[]) for d,r in words]
    for w,k,ro,i,j in ix: W[w]['kana'].append(dict(k=k,roma=ro,t=round(a+m[i].start*fr,3),v=round(a+m[j-1].start*fr,3),e=round(a+m[j-1].end*fr,3),s=round(float(np.mean([q.score for q in m[i:j]])),3)))
    for w in W: w['score']=round(float(np.mean([q['s'] for q in w['kana']])),3)
    return W,float(sc[0].sum())   # 尤度は全コマの和(候補どうしの比較用)
def best(s,a,b,words):
    cur=[(d,r if isinstance(r,str) else r[0]) for d,r in words]
    for i,(d,r) in enumerate(words):
        if isinstance(r,str): continue
        cand=[]
        for q in r: c=list(cur);c[i]=(d,q);cand.append((fit(s,a,b,c)[1],q))
        cur[i]=(d,max(cand)[1])
    return fit(s,a,b,cur)[0]
def lines(s,a,b,ls,sec,part):
    W=best(s,a,b,[w for l in ls for w in l]);o=[];i=0
    for l in ls:
        w=W[i:i+len(l)];i+=len(l);o.append(dict(section=sec,part=part,stem=s,text=' '.join(q['text'] for q in w),start=w[0]['kana'][0]['t'],end=w[-1]['kana'][-1]['e'],score=round(float(np.mean([q['score'] for q in w])),3),words=w))
    return o
L=[];by={}
for sec,a,b,ls in Y.LEAD: by[sec]=lines('主旋律',a,b,ls,sec,'主旋律');L+=by[sec]
for sec,a,b,ls in Y.BACK: L+=max((lines(s,a,b,ls,sec,'バックコーラス') for s in('掛け声','声ぜんぶ')),key=lambda o:np.mean([q['score'] for q in o]))
# 掛け声: バックの声だけを見て、行の頭から 2.2〜2.75 秒後に入る所を探す(3 回のサビをまとめて調べて決めた範囲)
def shout(sec,a,b,w,hi=None):
    c=[]
    for t in np.arange(a,b,.04):
        for d in(.65,.85,1.05):
            for r in w[1]:
                if sum(len(x) for _,x in chunks(r))*.02*2>d: continue
                W,_=fit('掛け声',t,t+d,[(w[0],r)],slice_=(a-3,b+4));K=W[0]['kana']
                c.append((float(np.mean([np.log(max(q['s'],1e-4)) for q in K])),t,W))
    c.sort(key=lambda q:-q[0]);sc,_,W=c[0]
    return dict(section=sec,part='掛け声',stem='掛け声',text=w[0],start=W[0]['kana'][0]['t'],end=W[0]['kana'][-1]['e'],score=round(float(np.exp(sc)),3),words=W)
for sec,i,w in Y.SH:
    a=by[sec][i]['start']; L.append(shout(sec,a+2.15,a+2.7,w))
for sec,t,w in getattr(Y,'SHOUT_AT',[]): L.append(shout(sec,t-.3,t+.3,w))
L.sort(key=lambda l:l['start']);json.dump(L,open(out,'w'),ensure_ascii=False,indent=1)
for l in L: print('%7.2f-%7.2f %.2f %s[%s] %s'%(l['start'],l['end'],l['score'],l['part'],l['stem'],l['text']),' '.join(w['read'] for w in l['words'] if not w['read'][0] in 'ぁ-ん' and '|' in w['read']),l.get('alt',''))
