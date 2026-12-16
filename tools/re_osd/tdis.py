# tdis.py LIB START LEN : robust Thumb disasm (skips bad halfwords), bl/blx targets in .plt resolved by GOT slot
import sys,struct,capstone
from elftools.elf.elffile import ELFFile
f=sys.argv[1]; e=ELFFile(open(f,'rb')); d=open(f,'rb').read()
segs=[(s['p_vaddr'],s['p_offset'],s['p_filesz']) for s in e.iter_segments() if s['p_type']=='PT_LOAD']
def v2o(v):
    for va,o,sz in segs:
        if va<=v<va+sz: return v-va+o
plt=e.get_section_by_name('.plt'); P0=plt['sh_addr']; P1=P0+plt['sh_size']
rel=e.get_section_by_name('.rel.plt'); ds=e.get_section_by_name('.dynsym')
got2name={r['r_offset']:ds.get_symbol(r['r_info_sym']).name for r in rel.iter_relocations()}
arm=capstone.Cs(capstone.CS_ARCH_ARM,capstone.CS_MODE_ARM)
arm.detail=True
def pltname(t):
    o=v2o(t); ins=list(arm.disasm(d[o:o+12],t))
    if len(ins)<3: return '?'
    ip=t+8+ins[0].operands[2].imm
    ip+=ins[1].operands[2].imm
    ip+=ins[2].operands[1].mem.disp
    return got2name.get(ip&0xffffffff,'?%x'%ip)
md=capstone.Cs(capstone.CS_ARCH_ARM,capstone.CS_MODE_THUMB)
a=int(sys.argv[2],16); end=a+int(sys.argv[3],16)
while a<end:
    o=v2o(a); got=False
    for ins in md.disasm(d[o:o+4],a,count=1):
        got=True; s=f"{ins.address:08x}: {ins.mnemonic:8s} {ins.op_str}"
        if ins.mnemonic in('bl','blx') and ins.op_str.startswith('#'):
            t=int(ins.op_str[1:],16)
            if P0<=t<P1: s+=f"  <{pltname(t)}>"
        print(s); a+=ins.size
    if not got: print(f"{a:08x}: .short"); a+=2
