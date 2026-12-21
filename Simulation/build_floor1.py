"""Floor-1 walkable polygons from plans.json + building_review.json (read-only inputs)."""
import json,sys,numpy as np,cv2
from scipy import ndimage
U=sys.argv[1] if len(sys.argv)>1 else '.'
L=lambda f:json.load(open(f"{U}/{f}.json"))
p,n,r=L("plans"),L("navigation"),L("building_review")
els=p['floors']['floor-1']['elements']
S=20; x0,y0=-92.0,-68.0; W,H=int(180*S),int(128*S)   # 5 cm grid
px=lambda pts:np.round((np.asarray(pts,float)-[x0,y0])*S).astype(np.int32)
wall=np.zeros((H,W),np.uint8); doorpts={}
for e in els:
    if e['type']=='IfcDoor': doorpts[e['id']]=[q for poly in e['polys'] for ring in poly for q in ring]; continue
    for poly in e['polys']:
        rings=[px(q) for q in poly]
        cv2.fillPoly(wall,rings,1); cv2.polylines(wall,rings,True,1,1)
def door_rect(i,thick=None,grow=0.0):
    (c,(a,b),ang)=cv2.minAreaRect(px(doorpts[i]).astype(np.float32))
    long_is_a=a>=b; ln,th=max(a,b),min(a,b)
    th=max(th,(thick or 0.5)*S); ln=ln+grow*S
    size=(ln,th) if long_is_a else (th,ln)
    ang_r=np.radians(ang); u=np.array([np.cos(ang_r),np.sin(ang_r)]); v=np.array([-u[1],u[0]])
    axis,normal=(u,v) if long_is_a else (v,u)
    return np.round(cv2.boxPoints((c,size,ang))).astype(np.int32),np.array(c),normal,th
floor1=[d['id'] for d in n['doors'] if d['floor']=='floor-1' and d['id'] in doorpts]
# 1) doors closed -> flood the outdoors
closed=wall.copy()
for i in floor1: cv2.fillPoly(closed,[door_rect(i,0.35,0.1)[0]],1)
lab,_=ndimage.label(closed==0)
out=lab==lab[0,0]
EXIT={'escape_exit':1,'main_entrance':2}
walk=(closed==0)&~out
exits=[]; shut=[]
for i in floor1:
    box,c,nv,th=door_rect(i,0.6,-0.1)
    side=[]
    for s in (1,-1):
        q=np.round(c+s*nv*(th/2+0.45*S)).astype(int); side.append(bool(out[q[1],q[0]]))
    t=r['doors'][i]['type']
    if any(side):
        if t not in EXIT: shut.append(i); continue
        s=1 if side[0] else -1
        axis=np.array([-nv[1],nv[0]])
        def quad(d0,d1,half): return np.round([c+s*nv*d0*S+axis*half*S, c+s*nv*d1*S+axis*half*S, c+s*nv*d1*S-axis*half*S, c+s*nv*d0*S-axis*half*S]).astype(np.int32)
        m=walk.astype(np.uint8); cv2.fillPoly(m,[box],1); cv2.fillPoly(m,[quad(0,2.0,1.0)],1); walk=m.astype(bool)
        exits.append({"door":i,"type":t,"priority":EXIT[t],"poly_px":quad(1.0,1.8,0.7)})
    else:
        m=walk.astype(np.uint8); cv2.fillPoly(m,[box],1); walk=m.astype(bool)
walk=cv2.morphologyEx(walk.astype(np.uint8),cv2.MORPH_OPEN,np.ones((3,3),np.uint8))
while True:   # remove diagonal pinch points (they make self-touching rings)
    a,b,c_,d=walk[:-1,:-1],walk[:-1,1:],walk[1:,:-1],walk[1:,1:]
    ys,xs=np.nonzero((a==d)&(b==c_)&(a!=b))
    if not len(ys): break
    for y,x in zip(ys,xs): walk[y:y+2,x:x+2]=0
lab,k=ndimage.label(walk)   # 4-connected
area=ndimage.sum(walk,lab,range(1,k+1))/S**2
world=lambda c:(c.reshape(-1,2)/S+[x0,y0]).round(3).tolist()
wings=[]
for j in np.argsort(-area):
    if area[j]<20: break
    m=(lab==j+1).astype(np.uint8)
    cs,hi=cv2.findContours(m,cv2.RETR_CCOMP,cv2.CHAIN_APPROX_SIMPLE)
    outer=[];holes=[]
    for c,h in zip(cs,hi[0]):
        a=cv2.approxPolyDP(c,0.8,True)
        if len(a)<3 or cv2.contourArea(a)<4: continue
        (outer if h[3]<0 else holes).append(world(a))
    ex=[]
    for e in exits:
        cen=e['poly_px'].mean(0).astype(int)
        if lab[cen[1],cen[0]]==j+1: ex.append({"door":e['door'],"type":e['type'],"priority":e['priority'],"polygon":world(e['poly_px'])})
    wings.append({"id":f"W{len(wings)+1:02d}","area_m2":round(float(area[j]),1),"boundary":outer[0],"holes":holes,"exits":ex,"_label":int(j+1)})
json.dump({"floor":"floor-1","wings":wings,"closed_exterior_doors":len(shut)},open('floor1_geometry.json','w'))
print("doors",len(floor1),"exits",len(exits),"exterior doors kept shut",len(shut),"components",k,"kept",len(wings))
for w in wings:
    c=np.argwhere(lab==w['_label']).mean(0)/S+[y0,x0]
    print(w['id'],w['area_m2'],"centre",c[::-1].round(),"holes",len(w['holes']),"exits",[(e['type'],e['door'][-5:]) for e in w['exits']])
print("small",int((area<20).sum()),"area",round(float(area[area<20].sum()),1))
# picture
img=np.full((H,W,3),255,np.uint8)
pal=[(230,200,150),(170,220,170),(160,190,250),(220,170,220),(150,230,230),(200,200,200),(240,180,180),(180,240,210)]
for k_,w in enumerate(wings):
    img[lab==w['_label']]=pal[k_%8] if w['exits'] else (80,80,255)
img[wall>0]=(0,0,0)
for e in exits: cv2.fillPoly(img,[e['poly_px']],(0,150,0) if e['priority']==1 else (0,140,255))
img=img[::-1].copy()
img=cv2.resize(img,None,fx=.55,fy=.55,interpolation=cv2.INTER_AREA)
for w in wings:
    c=np.argwhere(lab==w['_label']).mean(0)
    cv2.putText(img,w['id'],(int(c[1]*.55)-22,int((H-c[0])*.55)),0,1.1,(0,0,0),3)
cv2.imwrite('floor1_wings.png',img)

# 2) spawn points (indoors, >=0.35 m from walls, ~0.7 m apart) + geometry validation
rng=np.random.default_rng(1)
dist=ndimage.distance_transform_edt(walk)/S
for w in wings:
    cand=np.argwhere((lab==w['_label'])&(dist>=0.35)&~out)[:,::-1]
    g=cand[(cand[:,0]%14==0)&(cand[:,1]%14==0)]
    rng.shuffle(g)
    w['spawn_points']=(g/S+[x0,y0]).round(3).tolist() if w['exits'] else []
def validate(w):
    rings=[np.array(w['boundary'])]+[np.array(h) for h in w['holes']]
    A=np.vstack(rings); B=np.vstack([np.roll(q,-1,0) for q in rings])
    ring=np.concatenate([[k_]*len(q) for k_,q in enumerate(rings)]); idx=np.concatenate([np.arange(len(q)) for q in rings])
    size=np.array([len(q) for q in rings])[ring]
    bad=0
    cross=lambda a,b: a[...,0]*b[...,1]-a[...,1]*b[...,0]
    def pdist(P):   # distance of point P to all segments
        d=B-A; t=np.clip(((P-A)*d).sum(1)/np.maximum((d*d).sum(1),1e-12),0,1)
        return np.linalg.norm(P-A-t[:,None]*d,axis=1)
    for i in range(len(A)):
        same=ring==ring[i]
        adj=same&(np.isin((idx-idx[i])%size[i],[0,size[i]-1]))   # segments touching vertex i
        bad+=int((pdist(A[i])[~adj]<0.025).sum())
        adj2=same&(np.isin((idx-idx[i])%size[i],[0,1,size[i]-1]))
        o1=cross(B[i]-A[i],A-A[i]); o2=cross(B[i]-A[i],B-A[i]); o3=cross(B-A,A[i]-A); o4=cross(B-A,B[i]-A)
        bad+=int(((o1*o2<0)&(o3*o4<0)&~adj2).sum())
    return bad
for w in wings:
    if w['exits']: print(w['id'],"spawn pool",len(w['spawn_points']),"geometry problems",validate(w))
for w in wings: w.pop('_label')
json.dump({"floor":"floor-1","source":"plans.json + building_review.json","wings":[w for w in wings if w['exits']]},open('floor1_geometry.json','w'))
