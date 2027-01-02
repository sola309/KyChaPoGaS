# 行ごとに切り出して書き起こし、読みがどれだけ合うかを出す: check_song.py <aligned.json> <声.wav(主旋律)> <声.wav(掛け声)>
import sys,json,io,uuid,urllib.request,difflib,numpy as np,soundfile as sf,MeCab,jaconv
L=json.load(open(sys.argv[1]));X={'主旋律':sf.read(sys.argv[2]),'バックコーラス':sf.read(sys.argv[3])};T=MeCab.Tagger()
def tr(x,sr):
    f=io.BytesIO();sf.write(f,x,sr,format='WAV');bd=uuid.uuid4().hex
    body=f'--{bd}\r\nContent-Disposition: form-data; name="language"\r\n\r\nja\r\n--{bd}\r\nContent-Disposition: form-data; name="file"; filename="a.wav"\r\nContent-Type: audio/wav\r\n\r\n'.encode()+f.getvalue()+f'\r\n--{bd}--\r\n'.encode()
    return json.load(urllib.request.urlopen(urllib.request.Request('http://localhost:8089/transcribe',body,{'Content-Type':'multipart/form-data; boundary='+bd}),timeout=120))['text']
def yomi(s):
    o=''
    for l in T.parse(s).splitlines():
        c=l.split('\t')
        if len(c)>1: o+=c[1] or c[0]
    return jaconv.kata2hira(o).replace('ー','')
n=0;ok=0
for i,l in enumerate(L):
    if l['part'] not in X: continue
    nx=min([q['start'] for q in L if q['part']==l['part'] and q['start']>l['start']]+[l['end']+.4]);x,sr=X[l['part']]
    a=l['start']-.06;b=max(l['end'],min(nx-.03,l['end']+.5));t=tr(x[int(a*sr):int(b*sr)].mean(1),sr)
    jp=all('|' not in w['read'] for w in l['words']);r=difflib.SequenceMatcher(None,yomi(l['text']),yomi(t)).ratio();l['asr']=round(r,2)
    if l['part']=='主旋律': n+=1;ok+=r>=.6
    print('%s%.2f %.2f-%.2f %s → %s'%('' if r>=.6 else '★ ',r,l['start'],l['end'],l['text'],t[:36]))
print('主旋律',ok,'/',n);json.dump(L,open(sys.argv[1],'w'),ensure_ascii=False,indent=1)
