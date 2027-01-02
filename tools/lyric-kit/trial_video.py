# 歌詞のなぞり・口の形・掛け声の量・ドラムを並べた確認用の映像(曲の 72〜117 秒)
import json,numpy as np,soundfile as sf,subprocess,glob
from PIL import Image,ImageDraw,ImageFont
T='../../../outputs/anipafe2027/song/trial45/';W,H,FPS,OFF=960,548,24,72.0
fp=glob.glob('/usr/share/fonts/**/NotoSansCJK*Bold*',recursive=True)[0];F=lambda z:ImageFont.truetype(fp,z);f1,f2,f3,f4=F(52),F(26),F(18),F(34)
L=json.load(open(T+'lines.json'));N=45*FPS
def env(f):
    x,sr=sf.read(T+f);x=x.mean(1);h=sr/FPS;return np.array([x[int(i*h):int((i+1)*h)].std() for i in range(N)])
lead,back=env('kara_mix/sfvocals/Vocals.wav'),env('kara_mix/sfvocals/instrumental.wav');mx=lead.max()
dr=[x for x in json.load(open('/tmp/a69.json')) if x['analysis_type']=='audio_drums'][0]['result'];dr=dr if isinstance(dr,dict) else json.loads(dr);C=dr['classes']
ev={k:(v if isinstance(v,list) else v.get('times') or v.get('onsets')) for k,v in C.items()}
ev={k:[(e if isinstance(e,(int,float)) else e.get('t',e.get('time')) if isinstance(e,dict) else e[0]) for e in v] for k,v in ev.items()}
MO=[q for l in L for q in l['moras']]
def mouth(t):
    k=[i for i,q in enumerate(MO) if q['t']<=t]
    if not k: return None
    q=MO[k[-1]];n=MO[k[-1]+1]['t'] if k[-1]+1<len(MO) else q['t']+1.5
    if t>min(n,q['t']+2.2): return None
    if t<q['v'] and q['roma'][0] in 'mbp': return '閉'
    return 'ん' if q['roma']=='n' else q['roma'][-1]
SH={'a':(46,40),'i':(56,10),'u':(18,16),'e':(50,24),'o':(30,34),'ん':(36,4),'閉':(36,3)}
p=subprocess.Popen(['ffmpeg','-v','error','-y','-f','rawvideo','-pix_fmt','rgb24','-s',f'{W}x{H}','-r','24','-i','-','-i',T+'mix.wav','-c:v','libx264','-crf','18','-preset','veryfast','-threads','4','-vf','scale=out_color_matrix=bt709:out_range=tv,format=yuv420p','-colorspace','bt709','-c:a','aac','-b:a','192k','-t','45','-movflags','+faststart',T+'check_v1.mp4'],stdin=subprocess.PIPE)
for n in range(N):
    t=OFF+(n+.5)/FPS;im=Image.new('RGB',(W,H),'#14161c');d=ImageDraw.Draw(im)
    d.text((30,20),f"{int((OFF+n/FPS)//60)}:{(OFF+n/FPS)%60:05.2f}   {int(OFF*FPS)+n}f",font=f2,fill='#9aa3b2')
    cur=[l for l in L if l['start']-.5<=t<l['end']];l=cur[-1] if cur and t>=cur[-1]['start'] else (cur[0] if cur else None)
    if l:
        ka=[q['kana'] for q in l['moras']];w=f4.getlength(''.join(ka));x=W/2-w/2
        d.text((W/2,120),l['text'],font=f1,fill='#f2f2f4' if l['score']>=.35 else '#e0a040',anchor='mm')
        if l['score']<.35: d.text((W/2,70),'信頼度が低い(ずれているかも)',font=f3,fill='#e0a040',anchor='mm')
        for q in l['moras']: d.text((x,175),q['kana'],font=f4,fill='#ff5a5f' if q['t']<=t else '#5c6473');x+=f4.getlength(q['kana'])
    m=mouth(t);d.ellipse((400,260,560,420),outline='#39404e',width=3)
    if m: a,b=SH[m];d.ellipse((480-a,340-b,480+a,340+b),fill='#c8434f',outline='#f2b8bd',width=3)
    d.text((480,440),f'口の形  {m or "-"}',font=f2,fill='#e8e8ea',anchor='mm')
    for x,v,c,nm in((80,lead[n],'#4fa3e0','主旋律'),(180,back[n],'#e0683a','掛け声')):
        h=150*min(1,(v/mx)**.6);d.rectangle((x,420-h,x+60,420),fill=c);d.text((x+30,440),nm,font=f3,fill='#c9ced8',anchor='mm')
    for j,(k,nm) in enumerate((('kick','キック'),('snare','スネア'),('cymbal','シンバル'))):
        on=any(0<=t-e<.09 for e in ev[k]);x=690+j*90;d.ellipse((x-26,320-26,x+26,320+26),fill='#ffffff' if on else '#2b303b');d.text((x,370),nm,font=f3,fill='#c9ced8',anchor='mm')
    d.text((W/2,515),'歌詞は書き起こしから作った仮の物。1:30〜1:37 は言葉が不明なので空けてある',font=f3,fill='#7d8696',anchor='mm')
    p.stdin.write(im.tobytes())
p.stdin.close();p.wait()
