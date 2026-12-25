# exe 빌드 → dist\FramePlayer (폴더째 들고 다니는 포터블, 설정은 그 안의 data 폴더)
#          + FramePlayer-<버전>-windows-x64.zip (릴리즈용: data 폴더는 빼고 LICENSE·README를 넣음)
# 필요한 것: Python 3.12, pip install python-mpv pyinstaller
Set-Location $PSScriptRoot
$ErrorActionPreference = 'Stop'
$Version = (Select-String -Path frameplayer.py -Pattern "^VERSION = '(.+)'").Matches[0].Groups[1].Value

# 공식 배포 파일을 받아 지문(SHA256)이 맞을 때만 사용 (저장소에는 크기·출처 때문에 넣지 않음)
function Get-Dep($Name, $Url, $Member, $Hash) {
    if (Test-Path $Name) { return }
    $dl = Join-Path $env:TEMP "frameplayer-dl-$Name"
    Remove-Item -Recurse -Force $dl -ErrorAction SilentlyContinue
    New-Item -ItemType Directory $dl | Out-Null
    $ProgressPreference = 'SilentlyContinue'
    Invoke-WebRequest $Url -OutFile "$dl\pkg"
    if ($Member) { tar -xf "$dl\pkg" -C $dl $Member; $f = "$dl\$Member" } else { $f = "$dl\pkg" }  # 압축이 아니면 받은 파일 그대로
    if ((Get-FileHash $f -Algorithm SHA256).Hash -ne $Hash) { throw "내려받은 $Name 의 지문이 다릅니다" }
    Move-Item $f $Name
    Remove-Item -Recurse -Force $dl
}
# 재생 엔진 libmpv (shinchiro 빌드)
Get-Dep libmpv-2.dll 'https://github.com/shinchiro/mpv-winbuild-cmake/releases/download/20261210/mpv-dev-x86_64-20261210-git-afd386480c.7z' `
    libmpv-2.dll '0CDEA144D82472C0FA7B74E6184D30CBEA123D2BCAD9F4F8DEC9BDED4FCCB62A'
# libmpv가 시작할 때 꼭 찾는 Vulkan 로더 (그래픽 드라이버가 없는 PC엔 없어서 같이 넣음)
Get-Dep vulkan-1.dll 'https://sdk.lunarg.com/sdk/download/1.4.370.0/windows/VulkanRT-X64-1.4.370.0-Components.zip' `
    'VulkanRT-X64-1.4.370.0-Components/x64/vulkan-1.dll' '9498883131FF5CF0519700BDCDA52713C917B2355CC277AF8FADE5FD2FE45969'
# 유튜브 등 사이트 링크 열기 (프로그램이 못 열면 스스로 최신판으로 바꿈: yt-dlp -U)
Get-Dep yt-dlp.exe 'https://github.com/yt-dlp/yt-dlp/releases/download/2026.12.12/yt-dlp.exe' `
    '' '4ECF269CF8D492DF9A1E5C8B52658A2B531BB18CB7739045229707FA3D8C76B6'

$data = 'dist\FramePlayer\data'
$keep = Join-Path $env:TEMP 'FramePlayer-data-backup'
if (Test-Path $data) {  # 다시 빌드해도 내 설정·이어 보기 기록은 그대로 (PyInstaller가 dist 폴더를 지우므로)
    Remove-Item -Recurse -Force $keep -ErrorAction SilentlyContinue
    Move-Item $data $keep
}
$ErrorActionPreference = 'Continue'  # PyInstaller는 진행 메시지를 stderr로 씀
python -m PyInstaller --noconfirm --windowed --name FramePlayer --icon icon.ico `
    --add-binary "libmpv-2.dll;." --add-binary "vulkan-1.dll;." --add-data "resume.lua;." --add-data "icon.ico;." --add-data "yt-dlp.exe;." `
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
    z.write('VulkanRT-License.txt', 'FramePlayer/VulkanRT-License.txt')
'@ | python -
