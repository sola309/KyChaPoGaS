# 45 秒ぶんの行を、読み(かな)つきで MMS に合わせ、かなごとの時刻を作る
import json,numpy as np,torch,torchaudio,soundfile as sf,romkan,jaconv
from scipy.signal import resample_poly
from transformers import AutoModelForCTC
T='../../../outputs/anipafe2027/song/trial45/'
x,sr=sf.read(T+'kara_mix/sfvocals/Vocals.wav');x=resample_poly(x.mean(1),160,441).astype('float32')
m=AutoModelForCTC.from_pretrained('models/mms-karaoke-ja').cuda().eval();V=json.load(open('models/mms-karaoke-ja/vocab.json'))
W=[(80.35,87.3,[('何が正しくて','なにがただしくて'),('何がいけないのか','なにがいけないのか')]),(87.2,91.0,[('諦められない','あきらめられない')]),
(97.0,117,[('世界は何を選ぶ','せかいわなにおえらぶ'),('私はどこへ行く','わたしわどこえゆく'),('世界はいずれ望む','せかいわいずれのぞむ'),('未来へ行くけど','みらいえゆくけど'),('私はその代償を','わたしわそのだいしょうお'),('知らない','しらない')])]
small='ゃゅょぁぃぅぇぉ'
out=[]
for a,b,ls in W:
    z=x[int((a-72)*16000):int((b-72)*16000)];z=(z-z.mean())/z.std()
    with torch.no_grad(): lp=torch.log_softmax(m(torch.tensor(z)[None].cuda()).logits,-1).cpu()
    toks=[];idx=[]
    for li,(ja,ka) in enumerate(ls):
        mo=[]
        for c in ka:
            if c in small: mo[-1]+=c
            else: mo.append(c)
        for c in mo:
            r=romkan.to_roma(jaconv.hira2kata(c)).replace("n'",'n'); idx.append((li,c,r,len(toks)));toks+=[V[q] for q in r if q in V]
    al,sc=torchaudio.functional.forced_align(lp,torch.tensor([toks]),blank=29);sp=torchaudio.functional.merge_tokens(al[0],sc[0].exp(),blank=29);fr=len(z)/16000/lp.shape[1]
    L=[dict(text=ja,moras=[]) for ja,_ in ls]
    for k,(li,c,r,s) in enumerate(idx):
        e=idx[k+1][3] if k+1<len(idx) else len(toks); L[li]['moras'].append(dict(kana=c,roma=r,t=round(a+sp[s].start*fr,3),v=round(a+sp[e-1].start*fr,3),score=round(float(np.mean([q.score for q in sp[s:e]])),2)))
    for l in L: l['start']=l['moras'][0]['t']; l['score']=round(float(np.mean([q['score'] for q in l['moras']])),2); out.append(l); print('%.2f 信頼 %.2f %s'%(l['start'],l['score'],l['text']),' '.join('%s%.2f'%(q['kana'],q['t']) for q in l['moras']))
for l,n in zip(out,out[1:]+[None]): l['end']=min(n['start'] if n else 1e9,l['moras'][-1]['t']+1.6)
json.dump(out,open(T+'lines.json','w'),ensure_ascii=False,indent=1)
