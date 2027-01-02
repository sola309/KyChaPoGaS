# 試し: 仮の歌詞(書き起こし)を Qwen3-FA と カラオケ用 MMS で合わせて比べる
import json,numpy as np,soundfile as sf,torch,torchaudio
from scipy.signal import resample_poly
T='../../../outputs/anipafe2027/song/trial45/';OFF=72.0
L=[(80.3,87.0,[('何が正しくて','なにがただしくて','nani ga tadashikute'),('何がいけないのか','なにがいけないのか','nani ga ikenai no ka')]),
   (95.3,117.0,[('世界は何を選ぶ','せかいはなにをえらぶ','sekai wa nani wo erabu'),('私はどこへ行く','わたしはどこへゆく','watashi wa doko e yuku'),('世界はいずれ望む','せかいはいずれのぞむ','sekai wa izure nozomu'),('未来へ行くけど','みらいへゆくけど','mirai e yuku kedo'),('私はその代償を','わたしはそのだいしょうを','watashi wa sono daishou wo'),('知らない','しらない','shiranai')])]
def load(f):
    x,sr=sf.read(T+f);return resample_poly(x.mean(1),160,441).astype('float32')
SRC={'主旋律':load('kara_mix/sfvocals/Vocals.wav'),'声ぜんぶ':load('sf_medium/mix/vocals.wav')}
from qwen_asr import Qwen3ForcedAligner
q=Qwen3ForcedAligner.from_pretrained('models/qwen3-fa',dtype=torch.bfloat16,device_map='cuda:0')
from transformers import AutoModelForCTC,AutoProcessor
m=AutoModelForCTC.from_pretrained('models/mms-karaoke-ja',dtype=torch.float32).cuda().eval();V=json.load(open('models/mms-karaoke-ja/vocab.json'));V=V.get('jpn',V) if isinstance(next(iter(V.values())),dict) else V
blank=m.config.pad_token_id
R={}
for sn,x in SRC.items():
  for a,b,ls in L:
    w=x[int((a-OFF)*16000):int((b-OFF)*16000)]
    r=q.align(audio=(w,16000),text=''.join(k for k,_,_ in ls),language='Japanese')[0]; it=[(t.text,a+t.start_time,a+t.end_time) for t in r]
    buf='';k=0
    for k,(ja,_,_) in enumerate(ls):
        pos=sum(len(l[0]) for l in ls[:k]);c=0
        for t,s,e in it:
            if c>=pos-0 and c<pos+len(ja): R.setdefault((ls[k][0],round(a)),{}).setdefault('Qwen '+sn,(s,)) ; break_=0
            c+=len(t)
            if c>pos: 
                R[(ls[k][0],round(a))]['Qwen '+sn]=(s,);break
    # MMS
    z=(w-w.mean())/(w.std()+1e-7)
    with torch.no_grad(): lp=torch.log_softmax(m(torch.tensor(z)[None].cuda()).logits.float(),-1).cpu()
    toks=[];st=[]
    for _,_,ro in ls:
        st.append(len(toks)); toks+=[V[c] for c in ro.replace(' ','') if c in V]
    al,sc=torchaudio.functional.forced_align(lp,torch.tensor([toks]),blank=blank)
    sp=torchaudio.functional.merge_tokens(al[0],sc[0].exp(),blank=blank);fr=len(w)/16000/lp.shape[1]
    for k,(ja,_,_) in enumerate(ls): R[(ja,round(a))]['MMS '+sn]=(a+sp[st[k]].start*fr,float(np.mean([s.score for s in sp[st[k]:st[k+1] if k+1<len(st) else None]])))
for k,v in R.items(): print(k[0],{n:tuple(round(y,2) for y in t) for n,t in v.items()})
json.dump({k[0]:{n:list(t) for n,t in v.items()} for k,v in R.items()},open(T+'align_trial.json','w'),ensure_ascii=False,indent=1)
print('GPU最大GB',torch.cuda.max_memory_allocated()/1e9)
