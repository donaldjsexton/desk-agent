"""develop.py <name> [outdir] [--noauto]: CR2 -> graded JPEG (straighten, grade, sharpen)."""
import sys,os,cv2,numpy as np,rawpy
SRC='/mnt/ntfs/Halloween Photos'
def find_tilt(gray):
    h,w=gray.shape;s=1200/max(h,w);g=cv2.resize(gray,None,fx=s,fy=s)
    e=cv2.Canny(cv2.GaussianBlur(g,(3,3),0),60,160)
    L=cv2.HoughLinesP(e,1,np.pi/720,threshold=80,minLineLength=int(g.shape[1]*0.18),maxLineGap=8)
    if L is None: return 0.0
    a=[];wt=[]
    for x1,y1,x2,y2 in L.reshape(-1,4):
        ang=np.degrees(np.arctan2(y2-y1,x2-x1));ln=np.hypot(x2-x1,y2-y1)
        for base in (0,90,-90,180,-180):
            d=ang-base
            if abs(d)<=4: a.append(d);wt.append(ln)
    if len(a)<6: return 0.0
    a=np.array(a);wt=np.array(wt);med=np.median(a)
    m=abs(a-med)<0.8
    if m.sum()<5: return 0.0
    t=float(np.average(a[m],weights=wt[m]))
    return t if abs(t)>=0.3 else 0.0
def grade(x):
    # x float32 linear-ish sRGB 0..1 (already gamma encoded)
    lum=x@np.array([.2126,.7152,.0722],np.float32)
    # exposure: bring median luma to ~0.42
    med=np.median(lum[::8,::8]);g=np.clip(np.log(0.40)/np.log(max(med,0.05)),0.75,1.25)
    x=np.power(np.clip(x,0,1),g)
    # tone: lift shadows (matte), soft S-curve, highlight rolloff
    lum=x@np.array([.2126,.7152,.0722],np.float32)
    t=lum[...,None]
    sh=np.exp(-((t/0.22)**2))      # shadow mask
    x=x+0.030*sh                    # gentle lifted blacks
    s=x*x*(3-2*x)                   # smoothstep S-curve
    x=x*0.6+s*0.4
    hi=np.clip((t-0.75)/0.25,0,1);x=x*(1-0.12*hi)+0.12*hi*(0.75+0.25*np.tanh((x-0.75)*3)/np.tanh(0.75))  # roll off highlights
    # color: slight warm highlights, cooler shadows (modern split tone)
    t=(x@np.array([.2126,.7152,.0722],np.float32))[...,None]
    x=x+np.concatenate([0.012*t,0.004*t,-0.012*t],-1)*1.0
    x=x+np.concatenate([-0.008*(1-t),0.0*(1-t),0.012*(1-t)],-1)*sh
    # vibrance: boost low-sat, protect skin
    hsv=cv2.cvtColor(np.clip(x,0,1).astype(np.float32),cv2.COLOR_RGB2HSV)
    sat=hsv[...,1];hue=hsv[...,0]
    skin=((hue>8)&(hue<40)).astype(np.float32)
    hsv[...,1]=np.clip(sat*(1+0.18*(1-sat)*(1-0.6*skin)),0,1)
    x=cv2.cvtColor(hsv,cv2.COLOR_HSV2RGB)
    return np.clip(x,0,1)
def process(name,out,maxside=None,auto=True):
    x=(cv2.imread(os.path.expanduser(f'~/Pictures/halloween/prev/{name}.jpg'))[...,::-1]/255.0).astype(np.float32)
    # exposure first (auto-bright by percentile) done inside grade
    gray=cv2.cvtColor((x*255).astype(np.uint8),cv2.COLOR_RGB2GRAY)
    tilt=find_tilt(gray) if auto else 0.0
    x=grade(x)
    if tilt:
        h,w=x.shape[:2];M=cv2.getRotationMatrix2D((w/2,h/2),tilt,1.0)
        x=cv2.warpAffine(x,M,(w,h),flags=cv2.INTER_CUBIC,borderMode=cv2.BORDER_REFLECT)
        th=np.radians(abs(tilt));sc=np.cos(th)+np.sin(th)*max(w/h,h/w)
        cw,ch=int(w/sc),int(h/sc);x0,y0=(w-cw)//2,(h-ch)//2;x=x[y0:y0+ch,x0:x0+cw]
    if maxside:
        h,w=x.shape[:2];s=maxside/max(h,w)
        if s<1:x=cv2.resize(x,None,fx=s,fy=s,interpolation=cv2.INTER_AREA)
    # light sharpening
    b=cv2.GaussianBlur(x,(0,0),1.2);x=np.clip(x+0.35*(x-b),0,1)
    cv2.imwrite(out,(x[...,::-1]*255+0.5).astype(np.uint8),[cv2.IMWRITE_JPEG_QUALITY,93])
    return tilt
if __name__=='__main__':
    n=sys.argv[1];od=sys.argv[2] if len(sys.argv)>2 else os.path.expanduser('~/Pictures/halloween/edit')
    print(n,process(n,f'{od}/{n}.jpg',maxside=int(os.environ.get('MAXSIDE','0')) or None))
