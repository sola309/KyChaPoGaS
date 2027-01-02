import json,numpy as np,textgrid,torch,torchaudio,soundfile as sf,romkan,re
from scipy.signal import resample_poly
from transformers import AutoModelForCTC
T='../../../outputs/anipafe2027/song/trial45/'
x,sr=sf.read(T+'kara_mix/sfvocals/Vocals.wav');x=resample_poly(x.mean(1),160,441).astype('float32')
m=AutoModelForCTC.from_pretrained('models/mms-karaoke-ja').cuda().eval();V=json.load(open('models/mms-karaoke-ja/vocab.json'))
out=[];D=[]
for s in json.load(open(T+'phonsa/in.json')):
    tg=textgrid.TextGrid.fromFile(T+f"phonsa/out/alignment/{s['song_id']}.TextGrid"); print(s['song_id'],[(t.name,len(t)) for t in tg])
    w=next(t for t in tg if t.name=='pred word');P=[(i.mark,s['offset']+i.minTime,s['offset']+i.maxTime) for i in w if i.mark and i.mark not in '#@']
    ro=[romkan.to_roma(k).replace('xtsu','t') for k,_,_ in P]; toks=[];st=[]
    for r in ro: st.append(len(toks)); toks+=[V[c] for c in r if c in V]
    a=s['offset'];z=x[int((a-72)*16000):int((P[-1][2]+.4-72)*16000)];z=(z-z.mean())/z.std()
    with torch.no_grad(): lp=torch.log_softmax(m(torch.tensor(z)[None].cuda()).logits,-1).cpu()
    al,sc=torchaudio.functional.forced_align(lp,torch.tensor([toks]),blank=29);sp=torchaudio.functional.merge_tokens(al[0],sc[0].exp(),blank=29);fr=len(z)/16000/lp.shape[1]
    for i,(k,b,e) in enumerate(P):
        q=sp[st[i]:st[i+1] if i+1<len(st) else None]; t=a+q[0].start*fr; D.append(b-t); out.append(dict(kana=k,phonsa=[round(b,3),round(e,3)],mms=round(t,3),score=round(float(np.mean([y.score for y in q])),2)))
    print(' '.join(f"{o['kana']}{o['phonsa'][0]:.2f}/{o['mms']:.2f}" for o in out[-len(P):]))
D=np.array(D);print('差 Phonsa-MMS 中央 %.0fms 絶対中央 %.0fms 42ms以内 %.0f%% 83ms以内 %.0f%% 最大 %.0fms n=%d'%(np.median(D)*1e3,np.median(abs(D))*1e3,(abs(D)<.042).mean()*100,(abs(D)<.083).mean()*100,abs(D).max()*1e3,len(D)))
D2=D-np.median(D);print('ずれの平均を引くと 42ms以内 %.0f%%'%((abs(D2)<.042).mean()*100))
json.dump(out,open(T+'moras.json','w'),ensure_ascii=False,indent=0)
