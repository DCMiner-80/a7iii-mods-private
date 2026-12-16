# usage: strxref.py LIB string...   -> code literal words that PC-relatively point at the string (Thumb add rX,pc)
import sys,struct,array
from elftools.elf.elffile import ELFFile
f=sys.argv[1]; e=ELFFile(open(f,'rb')); d=open(f,'rb').read()
segs=[(s['p_vaddr'],s['p_offset'],s['p_filesz']) for s in e.iter_segments() if s['p_type']=='PT_LOAD']
def o2v(o):
    for va,oo,sz in segs:
        if oo<=o<oo+sz: return o-oo+va
tx=e.get_section_by_name('.text'); t0=tx['sh_offset']; tv=tx['sh_addr']; n=tx['sh_size']//4*4
w=array.array('I'); w.frombytes(d[t0:t0+n])
targets={}
for s in sys.argv[2:]:
    i=d.find(b'\0'+s.encode()+b'\0')+1
    targets[o2v(i)]=s
out={s:[] for s in sys.argv[2:]}
for k,x in enumerate(w):
    a=tv+4*k
    for sv,s in targets.items():
        pc=(sv-x)&0xffffffff
        if a-4096<pc<a:
            ao=pc-4-tv+t0
            if 0<=ao<len(d)-2:
                h=struct.unpack_from('<H',d,ao)[0]
                if (h & 0xff78)==0x4478: out[s].append((hex(a),hex(pc-4)))
for s,v in out.items(): print(s,len(v),v[:40])
