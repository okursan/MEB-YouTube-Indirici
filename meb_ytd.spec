# -*- mode: python ; coding: utf-8 -*-

import sys
from pathlib import Path

block_cipher = None
project_root = Path(SPECPATH)
src_dir = project_root / "src"
if str(src_dir) not in sys.path:
    sys.path.insert(0, str(src_dir))

from PyInstaller.utils.hooks import collect_all, collect_submodules

from meb_ytd import __app_name__, __author__, __version__
from meb_ytd.config import format_release_version_tag, parse_version_quad

release_tag = format_release_version_tag(__version__)
exe_name = f"MEB-YouTube-Indirici-{release_tag}"
icon_path = src_dir / "meb_ytd" / "assets" / "app.ico"
datas = [(str(icon_path), "meb_ytd/assets")] if icon_path.exists() else []
binaries = []


def _is_non_windows_selenium_manager(path_str: str) -> bool:
    norm = str(path_str).replace("\\", "/").lower()
    return (
        "selenium/webdriver/common/linux" in norm
        or "selenium/webdriver/common/macos" in norm
    )


selenium_datas, selenium_binaries, selenium_hiddenimports = collect_all("selenium")
datas += [
    entry
    for entry in selenium_datas
    if not _is_non_windows_selenium_manager(entry[0])
    and not _is_non_windows_selenium_manager(entry[1])
]
binaries += [
    entry
    for entry in selenium_binaries
    if not _is_non_windows_selenium_manager(entry[0])
    and not _is_non_windows_selenium_manager(entry[1])
]
truststore_hiddenimports = collect_submodules("truststore")

version_info = None
try:
    from PyInstaller.utils.win32.versioninfo import (
        FixedFileInfo,
        StringFileInfo,
        StringStruct,
        StringTable,
        VarFileInfo,
        VarStruct,
        VSVersionInfo,
    )

    ver_quad = parse_version_quad(__version__)
    version_info = VSVersionInfo(
        ffi=FixedFileInfo(
            filevers=ver_quad,
            prodvers=ver_quad,
            mask=0x3F,
            flags=0x0,
            OS=0x40004,
            fileType=0x1,
            subtype=0x0,
            date=(0, 0),
        ),
        kids=[
            StringFileInfo(
                [
                    StringTable(
                        "041f04b0",
                        [
                            StringStruct("CompanyName", __author__),
                            StringStruct("FileDescription", __app_name__),
                            StringStruct("FileVersion", __version__),
                            StringStruct("InternalName", exe_name),
                            StringStruct("OriginalFilename", f"{exe_name}.exe"),
                            StringStruct("ProductName", __app_name__),
                            StringStruct("ProductVersion", __version__),
                        ],
                    )
                ]
            ),
            VarFileInfo([VarStruct("Translation", [1055, 1200])]),
        ],
    )
except Exception:
    version_info = None

hiddenimports = sorted(
    {
        "truststore",
        "PIL._tkinter_finder",
        "yt_dlp",
        "selenium",
        "selenium.webdriver.chrome.webdriver",
        "selenium.webdriver.chrome.options",
        "selenium.webdriver.chrome.service",
        "selenium.webdriver.support.ui",
        *truststore_hiddenimports,
        *selenium_hiddenimports,
    }
)

a = Analysis(
    [str(src_dir / "meb_ytd" / "main.py")],
    pathex=[str(src_dir)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name=exe_name,
    icon=str(icon_path) if icon_path.exists() else None,
    version=version_info,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
