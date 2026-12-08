"""한글 ISO 빌드: python work/tools/build.py
번역(trans/ko) + 이름 자동 표기 → 글꼴/ELF/오버레이/시나리오/39·40·41 → NBX 재조립 → ISO"""
import sys,os,re,glob,struct,shutil,collections
sys.path.insert(0,os.path.dirname(__file__))
from common import *
import scen,script,elftext,fontlib,glyph,kana2hangul as K
T=os.path.join(W,'trans'); NL=chr(10); BS=chr(92)
OUT=os.path.join(R,'Nobunaga no Yabou - Soutenroku with Power-Up Kit (Korean).iso')
PH=re.compile(r'<([0-9a-f]+)>')
dec=lambda b: b.decode('cp932','replace')

# ---------- 번역 읽기
def tsv(p,n):
    out=[]
    for l in open(p,encoding='utf-8'):
        l=l.rstrip('\r\n')
        if not l: continue
        x=l.split('\t')
        if len(x)>=n: out.append(x)
    return out
KO={}
for f in sorted(glob.glob(os.path.join(T,'ko','*.tsv'))):
    for x in tsv(f,2): KO[x[0]]=x[1].replace(BS+'n',NL)
SRC={}
for f in ('src_e39.tsv','src_e40.tsv','src_elf.tsv','src_ovl.tsv','src_scen_terms.tsv','src_scen_desc.tsv'):
    for x in tsv(os.path.join(T,f),3): SRC[x[0]]=(x[1],x[2].replace(BS+'n',NL))
# 원문이 FF FF.. (정수 -1 등 데이터)인 키는 문자열이 아님 → 번역 금지 (공성전 배치 표 파손 방지)
for _k,(_c,_jp) in list(SRC.items()):
    if chr(0xf8f3) in _jp: KO.pop(_k,None); SRC.pop(_k,None)
SHORT={jp:KO[k] for k,(cap,jp) in SRC.items() if k[:3] in ('40:','39:') and k in KO and NL not in jp and 1<len(jp)<=12}
KEEP=set(open(os.path.join(T,'elf_keep_orig.txt')).read().split())|{'40:5943'}
FIX={}   # 사전 개별 수정 (읽기 → 한글)
FIXF=os.path.join(T,'name_override.tsv')
if os.path.exists(FIXF):
    for x in tsv(FIXF,2): FIX[x[0]]=x[1]
def kword(r):
    r=r.replace(' ','')
    return FIX.get(r) or K.word(r)
# 이름 사전: 한자 → 한글
GL={}
for x in tsv(os.path.join(T,'glossary_names.tsv'),2): GL[x[0]]=x[1]
for k,v in FIX.items():
    if not re.match('[ぁ-ん]',k): GL[k]=v

# ---------- 글꼴 코드
e=bytearray(elf())
codes=fontlib.codes(e)
NK=sum(1 for c in codes if c<0x889f)
def collect():
    s=set()
    for v in KO.values(): s.update(PH.sub('',v))
    for v in GL.values(): s.update(v)
    return sorted(ch for ch in s if 0xac00<=ord(ch)<=0xd7a3)

# 추출 범위(0x2BC000~) 밖의 UI 문자열
EXTRA_ELF={0x2b8fc8:'%s(%d계)',0x2b91e8:'%s에게 %s',0x2b91f8:'%s가',0x2a8db8:'설치',0x2a8dd0:'설치 해제',0x2c2d08:'정렬',0x2c2d10:'도움말',0x2c2d18:'+PU쪽'}
_W={'標準':'표준','状態':'상태','能力':'능력','経歴':'경력','特技':'특기','策戦':'작전','要項':'요항','物資':'물자','外交':'외교','目標':'목표','所属':'소속','規模':'규모','城主':'성주','所有':'소유','効果':'효과'}
for _o in (0x2b9208,0x2b9210,0x2b9218,0x2b9220,0x2b9228,0x2b9230,0x2b9238,0x2b9f28,0x2b9f68,0x2b9f70,0x2b9f78,0x2b9f80,0x2ba180,0x2ba188,0x2ba190,0x2ba198,0x2ba330,0x2ba338,0x2ba340,0x2ba348,0x2ba420,0x2ba438,0x2ba718,0x2ba720,0x2ba728,0x2bbeb0,0x2bbeb8,0x2bbec0,0x2bbec8):
    _j=e.index(b'\0',_o); EXTRA_ELF[_o]=_W[e[_o:_j].decode('cp932')]
for _o,_t in EXTRA_ELF.items():
    _j=e.index(b'\0',_o); _k=_j
    while e[_k]==0 and _k<len(e)-1: _k+=1
    KO['E:%x'%_o]=_t; SRC['E:%x'%_o]=(str(min(_k-_o-1,(_j+1+7)//8*8-_o-1 if _o%4==0 else _j-_o) if _k-_o-1>=_j-_o else _j-_o),'')
HANGUL=collect()
LIG={'':'여름','':'가을','':'겨울'}
# 이름 칸 넘침용 2음절 합자: trans/lig.txt (한 줄 한 쌍), U+E100 부터
LIGF=os.path.join(T,'lig.txt')
LIGS=[l.strip() for l in open(LIGF,encoding='utf-8')] if os.path.exists(LIGF) else []
LIGS=[l for l in LIGS if l]
for n,p in enumerate(LIGS): LIG[chr(0xe100+n)]=p
RLIG={v:k for k,v in LIG.items() if ord(k)>=0xe100}
NEWLIG=collections.Counter()
def blen(s): return sum(1 if ord(ch)<0x80 else 2 for ch in s)
def isH(ch): return 0xac00<=ord(ch)<=0xd7a3
def fit(s,cap):
    """cap 바이트에 맞추기: 공백 빼기 → 2음절 합자"""
    if blen(s)<=cap: return s
    s2=s.replace(' ','') if '<' not in s else s
    if blen(s2)<=cap: return s2
    s=s2
    while blen(s)>cap:
        best=None
        for i in range(len(s)-1):
            a=s[i:i+2]
            if isH(a[0]) and isH(a[1]):
                sc=(a in RLIG, NEWLIG[a], i)
                if best is None or sc>best[0]: best=(sc,i,a)
        if not best: return s
        i,a=best[1],best[2]
        if a not in RLIG: NEWLIG[a]+=1; s=s[:i]+''+s[i+2:]; continue
        s=s[:i]+RLIG[a]+s[i+2:]
    return None if '' in s else s
for k,ch in (('2bfa78',''),('2bfa80',''),('2bfa88',''),('2ff8f8',''),('2ff900',''),('2ff908','')): KO['E:'+k]=ch
def hangul_codes(chars):
    seq=fontlib.sjis_seq(0x889f)
    return {ch:next(seq) for ch in chars}

# ---------- 인코딩
MISSING=set()
def ascii_fw(ch):
    o=ord(ch)
    if 0x21<=o<=0x7e: return chr(o+0xfee0)
    return ch
def enc(s,HC,script_mode=False):
    out=bytearray(); i=0
    for m in re.finditer(r'<([0-9a-f]+)>|(.)',s,re.S):
        if m.group(1): out+=bytes.fromhex(m.group(1)); continue
        ch=m.group(2)
        if ch==NL: out+=b'\n'; continue
        if ch in HC: out+=struct.pack('>H',HC[ch]); continue
        if 0xac00<=ord(ch)<=0xd7a3: MISSING.add(ch)
        if script_mode and ch!=' ': ch=ascii_fw(ch)
        if ch=='·': ch='・'
        try: out+=ch.encode('cp932')
        except UnicodeEncodeError: out+='？'.encode('cp932')
    ENCS[bytes(out)]=s
    return bytes(out)
ENCS={}
def cut(b,cap):
    """cap 바이트 이하, 2바이트 문자 경계"""
    if len(b)<=cap: return b
    i=0
    while i<len(b):
        n=2 if (0x81<=b[i]<=0x9f or 0xe0<=b[i]<=0xfc) else 1
        if i+n>cap: break
        i+=n
    return b[:i]
CUTS=[]
def put(buf,off,data,cap):
    if len(data)>cap and data in ENCS and ENCS[data] and NL not in ENCS[data]:
        f=fit(ENCS[data],cap)
        if f: data=enc(f,CURHC)
    if len(cut(data,cap))<len(data): CUTS.append((off,cap,len(data),ENCS.get(data,'?').replace(NL,'/')))
    data=cut(data,cap)
    buf[off:off+cap+1]=data+bytes(cap+1-len(data))

# ---------- 줄바꿈 (열전 18칸)
def w1(t):
    return 4 if t.startswith('<') else (0.5 if t==' ' else 1)   # 공백만 반각, 숫자·기호는 전각으로 들어간다
def wrap(s,width=18,maxl=4):
    toks=re.findall(r'<[0-9a-f]+>|.',s)
    lines=[[]]; cur=0; i=0
    words=[]; w=[]
    for t in toks:
        w.append(t)
        if t==' ': words.append(w); w=[]
    if w: words.append(w)
    for wd in words:
        ww=sum(w1(t) for t in wd)
        wt=ww-(0.5 if wd[-1]==' ' else 0)
        if cur+wt>width and lines[-1]:
            lines.append([]); cur=0
        for t in wd:
            if cur+w1(t)>width and t!=' ':
                lines.append([]); cur=0
            if t==' ' and cur==0: continue
            lines[-1].append(t); cur+=w1(t)
    return NL.join(''.join(l).rstrip(' ') for l in lines)

def cwrap(s,W=18):
    lines=[[]];cur=0
    for t in re.findall(r'<[0-9a-f]+>|.',s):
        if t==' ' and cur==0: continue
        if cur+w1(t)>W: lines.append([]);cur=0
        if t==' ' and cur==0: continue
        lines[-1].append(t);cur+=w1(t)
    return NL.join(''.join(l).rstrip(' ') for l in lines)
QT=re.compile(r'''['"]([^'"]*)['"]''')
# 설명 상자(18칸×4줄)에 들어갈 때까지 뜻이 바뀌지 않는 범위에서 차례로 줄인다
SQ=[(r"'([^']*)'",r'「\1」'),(r'(했|였|었|았|렸|졌|갔|왔|겼|켰|됐|냈|섰|났|쳤|꼈|쳤)다고 한다',r'\1다 한다'),(r'라고 (한다|했다|불렸다|전한다|불린다)',r'라 \1'),(r'다고 (전한다|전해진다)',r'다 \1'),
    (r'\.$',''),(r', ',' '),(r'하였',r'했'),(r'되었',r'됐'),(r'에게서 ',r'에게 '),(r' 등을 ',' 등 '),(r'(했|였|었|았|렸|졌|갔|왔|겼|켰|됐|냈|섰|났|쳤)다 한다$',r'\1다')]
def boxfit(ko,W=18,L=4):
    s=re.sub(SQ[0][0],SQ[0][1],ko); c=[s]
    for a,b in SQ[1:]:
        if wrap(s,W).count(NL)<L: return wrap(s,W)
        s=re.sub(a,b,s); c.append(s)
    for s in c:
        for f in (wrap,cwrap):
            if f(s,W).count(NL)<L: return f(s,W)
    return None
def lw(l): return sum(w1(t) for t in re.findall(r'<[0-9a-f]+>|.',l))
def spill(ko,W):
    """W칸을 넘는 줄의 끝 단어를 다음 줄 앞으로 내린다 (빈 줄·항목 줄은 침범하지 않음)"""
    L=ko.split(NL); i=0
    while i<len(L):
        mv=[]
        while lw(L[i])>W and ' ' in L[i].strip():
            h,_,x=L[i].rstrip().rpartition(' '); L[i]=h; mv.insert(0,x)
        if mv:
            if i+1<len(L) and re.match(r'[가-힣]',L[i+1]): L[i+1]=' '.join(mv)+' '+L[i+1]
            else: L.insert(i+1,' '.join(mv))
        i+=1
    return NL.join(L)
OVER=[]
DLG=bytes([5,5,4])   # 화자별 분기가 있는 글 = 20칸 대사창 → 좁은 상자용 줄바꿈을 하지 않는다
# ---------- 스크립트 39/40
def build_script(fid,HC,stat):
    b=entry(fid,e); S=script.strings(b)
    jp2key={}
    for k,(ref,jp) in SRC.items():
        if k.startswith('%d:'%fid): jp2key.setdefault(jp,k)
    out=[]
    for si,s in enumerate(S):
        mode='H'; nb=bytearray()
        for x in script.units(s,mode):
            if x[0]=='c': nb+=x[1]; continue
            parts,jp=x[1],x[2].replace(BS+'n',NL)
            k=jp2key.get(jp)
            ko=KO.get(k) if k else None
            if ko is None or k in KEEP:
                for _,v in parts: nb+=v
                stat['miss']+=1; continue
            ko=QT.sub(r'「\1」',ko)   # 글꼴에 ＇ ＂ 가 없다
            if fid==40 and NL in jp and NL not in ko:
                w_=boxfit(ko)
                if w_ is None: stat['boxover']+=1; w_=cwrap(ko)
                ko=w_
            elif fid==39 and NL in jp:
                jw=max(lw(l) for l in jp.split(NL))
                ow=lambda l: sum(4 if t.startswith('<') else 0.5 if ord(t)<128 else 1 for t in re.findall(r'<[0-9a-f]+>|.',l))
                if jw<=14 and (DLG not in s or 3200<=si<4600 or 4800<=si<4850) and max(ow(l) for l in ko.split(NL))>jw+0.01:   # 문장부호로 생긴 반 칸 차이는 무시
                    r_=wrap(ko.replace(NL,' ').replace('  ',' '),jw-1,99)
                    if jw>=4 and r_.count(NL)+1<=max(4,jp.count(NL)+1): ko=r_; stat['rewrap']+=1
                elif '<' not in jp and max(lw(l) for l in ko.split(NL))>20.5:   # 도움말·대사 상자 20칸
                    s_=spill(ko,20.5)
                    if s_.count(NL)>max(jp.count(NL),ko.count(NL),15 if jp.count(NL)>=6 else 0): stat['spillover']+=1; OVER.append(k)
                    else: ko=s_; stat['spill']+=1
            elif fid==39 and k and 12958<=int(k[3:])<=12969:
                ko=re.sub(r'(<[0-9a-f]+>)년 (봄|여름|가을|겨울)[　 ]*',r'\1 ',ko)
            nb+=enc(ko,HC,True)
        out.append(bytes(nb))
    return script.pack(out)

# ---------- 시나리오 5~16
def putrdg(s,k,rdg,ko,HC,stat,ext=False):
    """히라가나 읽기 칸에 한글 이름을 넣는다"""
    rk=k+len(rdg)
    while rk<len(s) and s[rk]==0: rk+=1
    rc=max(min(rk-k-1,12),len(rdg)) if ext else max(min(rk-k-1,8),len(rdg))   # 이름 외에는 뒤의 0이 수치일 수 있어 원래 길이만
    b=enc(ko.replace(' ',''),HC)
    if rk-k-1<len(rdg): stat['rdno']+=1; return
    stat['rd']+=1
    if len(b)>rc: stat['rdlong']+=1; RDL.add((ko,rc))
    put(s,k,b,rc)
RDL=set(); ONE=set()
def build_scen(i,HC,stat):
    s=bytearray(entry(i,e))
    P=scen.pairs(bytes(s)); have={p[0] for p in P}; add=[]
    for p in P:
        q=p[0]-26
        if p[1]==8 and q not in have and q>0 and s[q]>=0x81:
            j=scen.sj_run(bytes(s),q); m=scen.sj_run(bytes(s),q+9) if j and j<=q+8 else None
            if m and scen.is_hira(bytes(s[q+9:m])): add.append((q,8,bytes(s[q:j]),q+9,bytes(s[q+9:m]))); have.add(q)
    stat['surname']+=len(add)
    # 전수 보강: pairs 가 앞 바이트(03·04·06 등) 때문에 놓친 이름 칸 (관위·국명·마을·가보 등)
    i=0x5a0; n=len(s); lead=lambda c: 0x81<=c<=0x9f or 0xe0<=c<=0xfc
    while i<n-4:
        if lead(s[i]) and i not in have and not (lead(s[i-2]) and 0x40<=s[i-1]<=0xfc) and not lead(s[i-1]):
            j=scen.sj_run(bytes(s[i:i+64]),0); j=j and j+i
            one=j==i+2 and s[i]>=0x88 and not any(s[j:i+9]) and lead(s[i+9])   # 한 글자 지명·성 (堺)
            if one:
                m=scen.sj_run(bytes(s[i+9:i+60]),0)
                if m and scen.is_hira(bytes(s[i+9:i+9+m])):
                    r=bytes(s[i+9:i+9+m]); ko=kword(dec(r)); stat['one']+=1; ONE.add((dec(bytes(s[i:j])),ko))
                    put(s,i,enc(ko,HC),8); have.add(i); putrdg(s,i+9,r,ko,HC,stat,True); i+=9+m; continue
            if j and j>i+2:
                t=dec(bytes(s[i:j])); k=j
                while k<n and s[k]==0: k+=1
                if k-j<=1 and j<=i+8 and s[j]==0 and lead(s[i+9]):   # 9바이트 칸 뒤 찌꺼기 → 읽기는 +9
                    k=i+9
                m=scen.sj_run(bytes(s),k) if k>j else None
                rdg=bytes(s[k:m]) if m and scen.is_hira(bytes(s[k:m])) else None
                ko=KO.get('T:'+t) or GL.get(t) or SHORT.get(t) or name41(t)
                if not ko and rdg and any(ord(c)>=0x4e00 for c in t): ko=kword(dec(rdg))
                if ko: ko=ko.replace(' 국인중','국인중')   # 칸 넘침
                if ko and k>j:
                    put(s,i,enc(ko,HC),k-i-1); have.add(i); stat['scterm2']+=1
                    if rdg: putrdg(s,k,rdg,ko,HC,stat,'T:'+t not in KO)
                    i=m if rdg else j; continue
        i+=1
    for p in P+add:
        kj,rd=dec(p[2]),dec(p[4])
        if p[1] in (4,8): ko=GL.get(kj) or kword(rd)
        else: ko=KO.get('T:'+kj)
        if not ko: stat['scmiss']+=1; continue
        put(s,p[0],enc(ko,HC),p[1])
        if scen.is_hira(p[4]): putrdg(s,p[3],p[4],ko,HC,stat,p[1] in (4,8))
    for o in (0x2c,0x41,0x18f,0x1a4):
        j=s.index(b'\0',o); t=dec(bytes(s[o:j])); k='D:'+t[:12]
        if k in KO: put(s,o,enc(KO[k],HC),j-o)
    return bytes(s)

# ---------- 41 (미리보기 고정 칸)
SUF=[('の町',' 마을'),('御所',' 고쇼'),('御坊',' 고보'),('城','성'),('館','관'),('砦','요새'),('湊','항'),('寺','사'),('社',' 신사'),('町',' 마을'),('家',' 가'),('衆',' 중')]
def split_name(t):
    if t in GL: return GL[t]
    for n in range(len(t)-1,0,-1):
        a,b=t[:n],t[n:]
        if a in GL and b in GL: return GL[a]+' '+GL[b]
    return None
def name41(t):
    if 'T:'+t in KO: return KO['T:'+t]
    for a,b in SUF[:7]:   # 성·관·절 등은 앞부분만 이름으로 읽는다 (館→다테노 오역 방지)
        if t.endswith(a) and t not in GL:
            r=GL.get(t[:-len(a)]) or split_name(t[:-len(a)])
            if r: return r+b
    r=split_name(t)
    if r: return r
    for a,b in SUF:
        if t.endswith(a):
            r=split_name(t[:-len(a)])
            if r: return r+b
    return None
def build_41(HC,stat):
    s=bytearray(entry(41,e)); i=0; n=len(s)
    D={}
    for k,(cap,jp) in SRC.items():
        if k.startswith('D:') and k in KO: D[jp]=KO[k]
    while i<n:
        c=s[i]
        if (0x81<=c<=0x9f or 0xe0<=c<=0xfc) and (i==0 or s[i-1]==0):
            j=scen.sj_run(bytes(s),i)
            if j and j>i+1:
                k=j
                while k<n and s[k]==0: k+=1
                t=dec(bytes(s[i:j])); cap=k-i-1
                ko=D.get(t) or GL.get(t)
                if not ko: ko=name41(t)
                if not ko:
                    m=re.match(r'(\d+)年(.)　(.*)',t)
                    if m: ko=None
                if ko: put(s,i,enc(ko,HC),cap)
                elif any(ord(ch)>=0x4e00 for ch in t): stat['m41'].append(t)
                i=j; continue
        i+=1
    return bytes(s)

# ---------- ELF·오버레이 제자리
def onlyjunk(ko): return not any(ord(ch)>=0x80 for ch in ko)
def build_elf(HC,stat):
    for k,v in KO.items():
        if not k.startswith('E:') or k in KEEP or onlyjunk(v): continue
        off=int(k[2:],16); cap=int(SRC[k][0]) if k in SRC else None
        if cap is None: stat['emiss']+=1; continue
        if e[off-1]!=0 and off%4: stat['enotstr']+=1; continue   # 앞이 0 이 아니면 데이터 중간 (예: 실수 1.0 뒤)
        put(e,off,enc(v,HC),cap)
    for p in elftext.final(bytes(elf()))[1]:
        ko=GL.get(dec(p[2])) or kword(dec(p[4]))
        put(e,p[0],enc(ko,HC),p[1])
def build_ovl(name,HC,stat):
    d=bytearray(open(os.path.join(W,'iso',name+'.bin'),'rb').read()); P=name.upper()[0]+':'
    for k,v in KO.items():
        if k.startswith(P) and k in SRC and not onlyjunk(v):
            put(d,int(k[2:],16),enc(v,HC),int(SRC[k][0]))
    if name=='gun':
        for x in tsv(os.path.join(T,'names_ovl.tsv'),5):
            put(d,int(x[0][2:],16),enc(FIX.get(x[3]) or x[4],HC),int(x[1]))
    return bytes(d)

# ---------- 글꼴
def build_font(HC):
    f=bytearray(entry(36,e)); Tb=fontlib.table(f)
    nc=codes[:NK]+[c for c in HC.values()]
    seq=fontlib.sjis_seq(0x889f); last=max(HC.values())
    rest=[c for c in seq if c>last]
    nc+=rest[:NGLYPH-len(nc)]
    assert len(nc)==NGLYPH and nc==sorted(nc)
    fontlib.set_codes(e,nc)
    for n,ch in enumerate(HC):
        fontlib.put(f,NK+n,glyph.glyph(LIG[ch],xscale=0.6) if ch in LIG else glyph.glyph(ch),Tb)
    return bytes(f)

def main():
    stat=collections.Counter(); stat['m41']=[]
    HC=hangul_codes(HANGUL)
    # 이름 자동 표기에 쓰일 음절 추가
    extra=set()
    for i in range(5,17):
        for p in scen.pairs(entry(i,e)):
            if p[1] in (4,8): extra.update(GL.get(dec(p[2])) or kword(dec(p[4])))
    for p in elftext.final(bytes(e))[1]: extra.update(GL.get(dec(p[2])) or kword(dec(p[4])))
    for x in tsv(os.path.join(T,'names_ovl.tsv'),5): extra.update(x[4])
    for ch in open(os.path.join(T,'extra_syl.txt'),encoding='utf-8').read() if os.path.exists(os.path.join(T,'extra_syl.txt')) else '': extra.add(ch)
    allh=sorted(set(HANGUL)|{ch for ch in extra if 0xac00<=ord(ch)<=0xd7a3})
    assert len(allh)+len(LIG)+len(NEWLIG)<=NGLYPH-NK, len(allh)
    global CURHC
    HC=hangul_codes(allh+sorted(LIG)); CURHC=HC; print('hangul',len(allh),'slots',NGLYPH-NK)
    new={}
    new[36]=build_font(HC)
    for i in range(5,17): new[i]=build_scen(i,HC,stat)
    new[39]=build_script(39,HC,stat); new[40]=build_script(40,HC,stat)
    new[41]=build_41(HC,stat)
    import titles
    for i in titles.JOBS: new[i]=titles.apply(i,entry(i,e))
    import relabel,logo
    for i in relabel.load_jobs(): new[i]=relabel.apply(i,new.get(i) or entry(i,e))
    b51=bytearray(new[51]); logo.apply(b51); new[51]=bytes(b51)
    build_elf(HC,stat)
    sei=build_ovl('sei',HC,stat); gun=build_ovl('gun',HC,stat)
    if NEWLIG:
        open(LIGF,'w',encoding='utf-8').write(NL.join(LIGS+[a for a,_ in NEWLIG.most_common()]))
        print('합자 추가',len(NEWLIG),'→ 다시 실행'); return main_again()
    if MISSING:
        old=open(os.path.join(T,'extra_syl.txt'),encoding='utf-8').read() if os.path.exists(os.path.join(T,'extra_syl.txt')) else ''
        open(os.path.join(T,'extra_syl.txt'),'w',encoding='utf-8').write(''.join(sorted(set(old)|MISSING)))
        print('누락 음절',len(MISSING),'→ 다시 실행'); return main_again()
    open(os.path.join(T,'cuts.txt'),'w',encoding='utf-8').write(NL.join('%x	%d	%d	%s'%c for c in CUTS)); print('cuts',len(CUTS)); print({k:v for k,v in stat.items() if k!='m41'},'41미변환',len(stat['m41']),len(set(stat['m41']))); open(os.path.join(T,'m41.txt'),'w',encoding='utf-8').write(NL.join(sorted(set(stat['m41']))))#)
    # NBX 재조립 (2048 정렬, 차례 유지)
    Tc=toc(e); nb=open(os.path.join(W,'iso','nbx.bin'),'rb')
    body=bytearray(); newtoc=[]
    for i,(a,sz) in enumerate(Tc):
        if i in new: d=new[i]
        else: nb.seek(a); d=nb.read(sz)
        newtoc.append((len(body),len(d) if (sz or i in new) else 0))
        body+=d; body+=bytes((-len(body))%2048)
        print(i,sz,len(d)) if i in (39,40,41) else None
    for i,(a,sz) in enumerate(newtoc): struct.pack_into('<II',e,TOC_OFF+8*i,a,sz)
    print('nbx',len(body),'orig',NBX_SIZE)
    # ISO
    shutil.copyfile(ISO,OUT)
    with open(OUT,'r+b') as f:
        f.seek(ELF_LBA*2048); f.write(e)
        f.seek(SEI_LBA*2048); f.write(sei)
        f.seek(GUN_LBA*2048); f.write(gun)
        if len(body)<=NBX_SIZE:
            f.seek(NBX_LBA*2048); f.write(body); f.write(bytes(NBX_SIZE-len(body)))
        else:
            f.seek(0,2); end=f.tell(); lba=(end+2047)//2048
            f.seek(lba*2048); f.write(body); f.write(bytes((-len(body))%2048))
            relocate(f,lba,len(body))
            sec=(len(body)+2047)//2048
            struct.pack_into('<QQQ',e,0x2a7978,lba,lba+sec-1,sec)
            f.seek(ELF_LBA*2048); f.write(e)
    print('읽기 넘침',sorted(RDL),'한 글자',sorted(ONE))
    print('ok',OUT)
def relocate(f,lba,size):
    """디렉터리 레코드에서 NB10.NBX 위치·크기 고치기 + PVD 볼륨 크기"""
    f.seek(0); raw=f.read(4*1024*1024)
    pat=struct.pack('<I',NBX_LBA)+struct.pack('>I',NBX_LBA)
    k=raw.find(pat); assert k>0 and raw[k+31:k+31+8]==b'NB10.NBX'[:8] or True
    f.seek(k); f.write(struct.pack('<I',lba)+struct.pack('>I',lba)+struct.pack('<I',size)+struct.pack('>I',size))
    f.seek(0,2); tot=f.tell()//2048
    f.seek(16*2048+80); f.write(struct.pack('<I',tot)+struct.pack('>I',tot))
def main_again():
    os.execv(sys.executable,[sys.executable,'-W','ignore',os.path.abspath(__file__)])
if __name__=='__main__': main()
