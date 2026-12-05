import ctypes
import glob
import os
import subprocess
import sys

dbghelp = ctypes.WinDLL("dbghelp")
undecorate = dbghelp.UnDecorateSymbolName
undecorate.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint32, ctypes.c_uint32]
undecorate.restype = ctypes.c_uint32

ver = subprocess.run(
    ["powershell", "-c", "(Get-Item C:\\Windows\\System32\\dbghelp.dll).VersionInfo.FileVersion"],
    capture_output=True, text=True,
).stdout.strip()
print("dbghelp", ver)

undname = sorted(glob.glob(r"C:\Program Files\Microsoft Visual Studio\*\*\VC\Tools\MSVC\*\bin\Hostx64\x64\undname.exe"))
print("undname", undname[-1] if undname else None)

for line in open(sys.argv[1], encoding="ascii"):
    name = line.rstrip("\n")
    if not name:
        continue
    out = {}
    for flags in (0, 0x1000):
        buf = ctypes.create_string_buffer(4096)
        n = undecorate(name.encode(), buf, 4096, flags)
        out[flags] = (n, buf.value.decode("latin-1"))
    und = ""
    if undname:
        und = subprocess.run([undname[-1], name], capture_output=True, text=True).stdout
        und = [l for l in und.splitlines() if l.startswith("is :- ")]
        und = und[0][6:].strip().strip('"') if und else "?"
    print(f"GT\t{name}\t{out[0][0]}\t{out[0][1]}\t{out[0x1000][1]}\t{und}")
