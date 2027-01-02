import numpy as np,soundfile as sf,io,json,urllib.request,uuid
T='../../../outputs/anipafe2027/song/trial45/'
def tr(x,sr):
    f=io.BytesIO();sf.write(f,x,sr,format='WAV');bd=uuid.uuid4().hex
    body=b''.join([f'--{bd}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k,v in(('language','ja'),('timestamps','0'))])+f'--{bd}\r\nContent-Disposition: form-data; name="file"; filename="a.wav"\r\nContent-Type: audio/wav\r\n\r\n'.encode()+f.getvalue()+f'\r\n--{bd}--\r\n'.encode()
    return json.load(urllib.request.urlopen(urllib.request.Request('http://localhost:8089/transcribe',body,{'Content-Type':'multipart/form-data; boundary='+bd}),timeout=120))['text']
src={'旧 HTDemucs':None,'新 声ぜんぶ':T+'sf_medium/mix/vocals.wav','新 主旋律':T+'kara_mix/sfvocals/Vocals.wav','新 掛け声':T+'kara_mix/sfvocals/instrumental.wav'}
cut=[0,8.6,14.6,23.6,31.4,38,45]
for a,b in zip(cut,cut[1:]):
    print('--',72+a,72+b)
    for k,f in src.items():
        if f is None: x,sr=sf.read('../../../outputs/anipafe2027/song/stems/vocals.wav',start=int((72+a)*44100),stop=int((72+b)*44100))
        else: x,sr=sf.read(f,start=int(a*44100),stop=int(b*44100))
        if 20*np.log10(x.std()+1e-9)<-45: continue
        print('  ',k,tr(x.mean(1),sr)[:70])
