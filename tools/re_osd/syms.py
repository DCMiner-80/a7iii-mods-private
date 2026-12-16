import sys,re,subprocess
from elftools.elf.elffile import ELFFile
# usage: syms.py LIB REGEX  -> exported/imported dynsym matching (demangled)
e=ELFFile(open(sys.argv[1],'rb')); s=e.get_section_by_name('.dynsym')
names=[(x.name,x['st_value'],x['st_shndx']) for x in s.iter_symbols() if x.name]
dem=subprocess.run(['c++filt'],input='\n'.join(n for n,_,_ in names),capture_output=True,text=True).stdout.split('\n')
rx=re.compile(sys.argv[2],re.I)
for (n,v,sh),d in zip(names,dem):
    if rx.search(d): print(f"{'DEF' if sh!='SHN_UNDEF' else 'imp'} {v:#010x} {d}")
