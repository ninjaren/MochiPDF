# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['pdf_reader.py'],
    pathex=[],
    binaries=[],
    datas=[('assets', 'assets')],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # 這些是目前 Python 環境裡的可選套件，閱讀器沒有使用，排除後可大幅縮小單檔版本。
    excludes=[
        'pandas', 'scipy', 'matplotlib', 'PySide6', 'shiboken6',
        'sqlalchemy', 'pyarrow', 'openpyxl', 'pytest', 'mypy',
        'grpc', 'opentelemetry', 'aiohttp', 'pydantic', 'fsspec',
        'psycopg', 'psycopg2', 'requests', 'cryptography',
    ],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='MochiPDF',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['assets\\mochi_pdf.ico'],
)
