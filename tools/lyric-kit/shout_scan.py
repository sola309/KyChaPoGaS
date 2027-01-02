# 掛け声の位置を、短い窓をずらして探す。同じ掛け声は、行の頭からの位置が同じと考えて足し合わせる
import sys;sys.argv=['x']+sys.argv[1:]
exec(open(__file__.replace('shout_scan','align_song')).read().split("L=[];by={}")[0])
by={sec:lines('主旋律',a,b,ls,sec,'主旋律') for sec,a,b,ls in Y.LEAD if 'サビ' in sec}
for s in by: print(s,by[s][0]['start'],[round(l['start']-by[s][0]['start'],2) for l in by[s]])
base={s:by[s][2]['start']-5.58 for s in by}   # 3 行目から逆算したサビの頭
print(base)
FR=.02;ROW=2.7907
def sc(s,t,w,r):       # 窓 [t,t+w] に r を置いた 1 字あたりの平均確率(幾何)
    sec=next(x for x in base if base[x]-3<=t<=base[x]+45) ;a0=base[sec]-3;lp=LP[(s,sec)]
    i=int((t-a0)/FR);z=lp[:,i:i+int(w/FR)];tok=[V[c] for _,ro in chunks(r) for c in ro if c in V]
    if z.shape[1]<len(tok)*2: return -9,None
    al,q=torchaudio.functional.forced_align(z,torch.tensor([tok]),blank=BL);m=torchaudio.functional.merge_tokens(al[0],q[0].exp(),blank=BL)
    return float(np.mean([np.log(max(x.score,1e-4)) for x in m])),t+m[0].start*FR
LP={(s,x):logp(s,base[x]-3,base[x]+46) for s in X for x in base}
G={}
for sec,i,w in Y.SH: G.setdefault(w[0],[]).append((sec,i,w[1]))
for nm,I in G.items():
    rows=[]
    for s in('掛け声','声ぜんぶ'):
        for r in I[0][2]:
            for off in np.arange(.8,4.6,.06):
                for w in(.7,1.1):
                    v=[sc(s,base[x]+i*ROW+off,w,r) for x,i,_ in I]; rows.append((np.mean([q[0] for q in v]),s,r,round(off,2),w,[round(q[1]-base[x]-i*ROW,2) for q,(x,i,_) in zip(v,I) if q[1]]))
    rows.sort(key=lambda q:-q[0]);print('##',nm,len(I),'か所');[print('   %.2f %s %s +%.2f 窓%.1f 頭%s'%q) for q in rows[:5]]
    print('   中央値 %.2f'%np.median([q[0] for q in rows]))
