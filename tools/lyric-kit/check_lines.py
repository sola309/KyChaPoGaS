import json,numpy as np,soundfile as sf
src=open('asr_cmp.py').read().split("src={")[0]; exec(src)
R=json.load(open(T+'align_trial.json')); x,sr=sf.read(T+'kara_mix/sfvocals/Vocals.wav');x=x.mean(1)
for eng in('MMS 主旋律','Qwen 主旋律'):
    print('##',eng); ks=list(R); ts=[R[k][eng][0] for k in ks]
    for i,k in enumerate(ks):
        e=ts[i+1] if i+1<len(ks) and ts[i+1]-ts[i]<9 else ts[i]+(6.5 if k=='何がいけないのか' and eng[0]=='Q' else 3.2)
        y=x[int((ts[i]-72)*sr):int((e-72)*sr)]; print('%.2f-%.2f 期待[%s] → %s'%(ts[i],e,k,tr(y,sr)[:40] if len(y)>sr*.3 else '短すぎ'))
