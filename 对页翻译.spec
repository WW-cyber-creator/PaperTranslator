# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_all

datas = [('assets/translate-en_zh-1_9/model', 'assets/translate-en_zh-1_9/model'), ('assets/translate-en_zh-1_9/sentencepiece.model', 'assets/translate-en_zh-1_9'), ('assets/translate-en_zh-1_9/README.md', 'assets/translate-en_zh-1_9')]
datas.append(('.venv/Lib/site-packages/sentencepiece.libs', 'sentencepiece.libs'))
datas.append(('glossary.txt', '.'))
binaries = []
hiddenimports = []
tmp_ret = collect_all('ctranslate2')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]


a = Analysis(
    ['reader.py'],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='论文英译中',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='论文英译中',
)


