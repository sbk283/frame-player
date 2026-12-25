# 프레임 플레이어

1프레임 단위로 앞뒤를 오가며 볼 수 있는 Windows용 동영상 플레이어입니다.
팟플레이어 기본 단축키를 그대로 쓰고, 설치 없이 폴더째 들고 다니는 포터블 방식입니다.

## 내려받기

1. [Releases](../../releases/latest)에서 `FramePlayer-<버전>-windows-x64.zip`을 받습니다.
2. 압축을 풀고 `FramePlayer` 폴더 안의 `FramePlayer.exe`를 실행합니다. 설치할 것은 없습니다.
   - `FramePlayer.exe` 옆의 `_internal` 폴더도 같이 있어야 합니다.
   - Windows 10/11 64비트에서 동작합니다.
3. 처음 실행할 때 "Windows의 PC 보호" 창이 뜨면 **[추가 정보] → [실행]** 을 누르세요.
   코드 서명을 하지 않은 프로그램이라 뜨는 경고입니다.

## 주요 기능

- **1프레임 이동**: `D` / `F`, 또는 탐색바 위에서 마우스 휠. 현재 프레임 번호와 1/1000초 시간이 늘 보입니다.
- **거의 모든 코덱**: H.264, H.265, AV1, VP9, ProRes, WMV, DivX 등 (mpv·FFmpeg 엔진). 하드웨어 가속 지원.
- **팟플레이어 기본 단축키 약 80개**: 탐색, 속도, 구간 반복, 자막·소리 싱크, 명도·대비, 회전, 화면 비율 등. `F1`로 전체 목록.
- **링크로 보기**: 유튜브 등 동영상 링크를 복사한 뒤 플레이어에서 `Ctrl+V` (또는 `링크` 버튼 · `Ctrl+U`).
  1프레임 이동·구간 내보내기도 파일과 똑같이 됩니다. 사이트 영상은 1080p까지 받습니다 ([yt-dlp](https://github.com/yt-dlp/yt-dlp)).
- **유튜브 라이브를 처음부터 전부**: 방송 중인 유튜브 라이브를 열면 방송 시작부터 지금까지 전부 불러와 탐색바로 어디든 오갈 수 있습니다
  (처음부터 / 실시간 선택, 최대 120시간). 1프레임 이동·구간 내보내기도 방송 중에 됩니다. 막 끝난 방송도 바로 처음부터 볼 수 있습니다.
- **실시간 버튼**: 라이브를 지금까지 새로 불러와 방송 중인 장면으로 이동합니다 (유튜브·치지직·SOOP·트위치).
- **다시보기**: 치지직(방송이 끝나면 바로 올라오는 다시보기 포함)·SOOP 등 다시보기 링크도 열고 자를 수 있습니다.
- **구간 내보내기** (`Alt+C`): `[` `]`로 정한 구간을 프레임 단위로 정확히 잘라 mp4로 저장.
  PC에 ffmpeg가 있으면 무손실 빠른 자르기도 됩니다 (사이트 영상 제외).
- **현재 화면 캡처** (`Ctrl+E`) · **클립보드로 복사** (`Ctrl+C`)
- **이어 보기**: 전에 보던 위치가 있으면 열 때 물어봅니다.
- **항상 위에** (📌 버튼, `Ctrl+T`), 창 크기를 영상 해상도에 맞춤, 전체 화면
- **환경 설정** (`F5`): 기본 / 재생 / 영상 / 소리 / 자막 / 캡처 / 마우스 / 연결(기본 앱 설정)
- **새 버전 알림**: 시작할 때 새 버전이 있으면 알려 줍니다 (오른쪽 클릭 메뉴 › 새 버전 확인, 환경 설정에서 끄기).
- 끌어다 놓기, 같은 폴더의 이전·다음 파일 (`PgUp` / `PgDn`), 최근 파일, 오른쪽 클릭 메뉴

## 자주 쓰는 단축키

| 키 | 동작 |
|---|---|
| Space · 화면 클릭 | 재생 / 일시 정지 |
| D / F | 이전 / 다음 프레임 |
| ← / → | 5초 뒤로 / 앞으로 (Ctrl 30초, Shift 60초) |
| X / C / Z | 느리게 / 빠르게 / 기본·이전 속도 |
| [ / ] / \ | 구간 반복 시작 / 끝 / 사용·해제 |
| G | 시간 또는 `#프레임번호`로 이동 |
| Ctrl+V · Ctrl+U | 복사한 링크 바로 열기 · 링크 입력해서 열기 |
| Alt+C | 구간 내보내기 |
| Ctrl+E / Ctrl+C | 화면 캡처 / 클립보드로 복사 |
| Enter · 더블클릭 | 전체 화면 |
| F5 / F1 | 환경 설정 / 단축키 목록 |

## 설정은 어디에 저장되나요

환경 설정과 이어 보기 기록은 `FramePlayer.exe` 옆의 `data` 폴더에 저장됩니다.
폴더째 옮기면 설정도 따라갑니다. `Program Files`처럼 쓸 수 없는 곳에 두면 `%APPDATA%\FramePlayer`에 저장합니다.

## 직접 빌드하기

```powershell
pip install python-mpv pyinstaller
.\build.ps1
```

`build.ps1`이 재생 엔진(`libmpv-2.dll`)과 Vulkan 로더(`vulkan-1.dll`), yt-dlp를 공식 배포처에서 받아 지문(SHA256)을 확인한 뒤 exe와 릴리즈 zip을 만듭니다.
개발 중에는 `python frameplayer.py [영상파일]`로 바로 실행할 수 있습니다.

자체검사: `python frameplayer.py --selftest <영상파일>` (같은 폴더에 영상 2개 이상, 검사용 창이 잠깐 뜹니다)

## 라이선스

이 프로그램은 [GPL-3.0](LICENSE)으로 배포합니다. 함께 들어 있는 오픈소스:

- [mpv / libmpv](https://github.com/mpv-player/mpv) (GPL-2.0 이상) — 윈도우 빌드: [shinchiro/mpv-winbuild-cmake](https://github.com/shinchiro/mpv-winbuild-cmake/releases/tag/20261210) `20261210`.
  이 빌드에는 [FFmpeg](https://ffmpeg.org/)와 x264 등 GPL 라이브러리가 들어 있으며, 각 소스는 위 저장소의 빌드 스크립트에 적힌 곳에서 받을 수 있습니다.
- [Vulkan 로더](https://github.com/KhronosGroup/Vulkan-Loader) (Apache-2.0) — LunarG Vulkan Runtime `1.4.370.0`, [VulkanRT-License.txt](VulkanRT-License.txt)
- [yt-dlp](https://github.com/yt-dlp/yt-dlp) (Unlicense) `2026.12.12` — 사이트를 못 열면 프로그램이 `yt-dlp -U`로 최신판으로 바꿉니다.
- [python-mpv](https://github.com/jaseg/python-mpv) (GPL-2.0 이상 또는 LGPL-2.1 이상)
- [Python](https://www.python.org/) (PSF 라이선스), Tcl/Tk (BSD 계열), [PyInstaller](https://pyinstaller.org/) 실행 부분 (GPL-2.0 + 배포 예외)
