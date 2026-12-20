# exe 빌드 → dist\FramePlayer (폴더째 들고 다니는 포터블, 설정은 그 안의 data 폴더)
#          + FramePlayer-<버전>-windows-x64.zip (릴리즈용: data 폴더는 빼고 LICENSE·README를 넣음)
# 필요한 것: Python 3.12, pip install python-mpv pyinstaller
Set-Location $PSScriptRoot
$ErrorActionPreference = 'Stop'
$Version = (Select-String -Path frameplayer.py -Pattern "^VERSION = '(.+)'").Matches[0].Groups[1].Value

# 재생 엔진(libmpv)이 없으면 공식 빌드에서 받아 옴. 지문(SHA256)이 맞을 때만 사용
$mpvUrl = 'https://github.com/shinchiro/mpv-winbuild-cmake/releases/download/20261210/mpv-dev-x86_64-20261210-git-afd386480c.7z'
$mpvHash = '0CDEA144D82472C0FA7B74E6184D30CBEA123D2BCAD9F4F8DEC9BDED4FCCB62A'
if (-not (Test-Path libmpv-2.dll)) {
    $dl = Join-Path $env:TEMP 'frameplayer-mpv-dev'
    Remove-Item -Recurse -Force $dl -ErrorAction SilentlyContinue
    New-Item -ItemType Directory $dl | Out-Null
    $ProgressPreference = 'SilentlyContinue'
    Invoke-WebRequest $mpvUrl -OutFile "$dl\mpv-dev.7z"
    tar -xf "$dl\mpv-dev.7z" -C $dl libmpv-2.dll
    if ((Get-FileHash "$dl\libmpv-2.dll" -Algorithm SHA256).Hash -ne $mpvHash) { throw '내려받은 libmpv-2.dll의 지문이 다릅니다' }
    Move-Item "$dl\libmpv-2.dll" .
    Remove-Item -Recurse -Force $dl
}

$data = 'dist\FramePlayer\data'
$keep = Join-Path $env:TEMP 'FramePlayer-data-backup'
if (Test-Path $data) {  # 다시 빌드해도 내 설정·이어 보기 기록은 그대로 (PyInstaller가 dist 폴더를 지우므로)
    Remove-Item -Recurse -Force $keep -ErrorAction SilentlyContinue
    Move-Item $data $keep
}
$ErrorActionPreference = 'Continue'  # PyInstaller는 진행 메시지를 stderr로 씀
python -m PyInstaller --noconfirm --windowed --name FramePlayer --icon icon.ico `
    --add-binary "libmpv-2.dll;." --add-data "resume.lua;." --add-data "icon.ico;." `
    --exclude-module PIL --exclude-module numpy frameplayer.py  # PIL은 자체검사 스크린샷에만 씀
$built = $LASTEXITCODE
if (Test-Path $keep) { Move-Item $keep $data }
if ($built -ne 0) { exit $built }
$env:FP_ZIP = "FramePlayer-$Version-windows-x64.zip"
@'
import os, zipfile
src = os.path.join('dist', 'FramePlayer')
with zipfile.ZipFile(os.environ['FP_ZIP'], 'w', zipfile.ZIP_DEFLATED) as z:
    for root, dirs, files in os.walk(src):
        if root == src:
            dirs[:] = [d for d in dirs if d != 'data']  # 내 설정·기록은 배포 파일에 넣지 않음
        for f in files:
            p = os.path.join(root, f)
            z.write(p, os.path.relpath(p, 'dist'))
    z.write('LICENSE', 'FramePlayer/LICENSE.txt')
    z.write('README.md', 'FramePlayer/README.md')
'@ | python -
