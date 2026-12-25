"""프레임 플레이어: libmpv 기반 동영상 플레이어. PotPlayer 기본 단축키·환경 설정 + 1프레임 앞/뒤 이동.
실행:     python frameplayer.py [영상파일]
자체검사: python frameplayer.py --selftest 영상파일 [--input]
          (같은 폴더에 영상 2개 이상. --input 은 실제 마우스·키 입력과 클립보드까지 검사: 쓰는 중엔 돌리지 말 것)
exe 빌드: build.ps1
"""
import ctypes, ctypes.wintypes, json, math, os, queue, re, struct, sys, threading, time, tkinter as tk, urllib.parse, urllib.request, winreg
from tkinter import filedialog, messagebox, simpledialog, ttk

VERSION = '1.3.0'  # build.ps1이 이 값을 읽어 릴리즈 파일 이름에 씀
HERE = getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__)))
os.environ['PATH'] = HERE + os.pathsep + os.environ['PATH']
import mpv  # noqa: E402  libmpv-2.dll을 PATH에서 찾으므로 위 줄 다음에 import

OLD_APPDIR = os.path.join(os.environ.get('APPDATA', HERE), 'FramePlayer')  # 예전 버전의 저장 위치
YTDLP = os.path.join(HERE, 'yt-dlp.exe')  # 유튜브 등 사이트 주소 → 영상 주소 (mpv가 PATH에서 찾아 씀)
YTDL_SORT = 'res:1080,fps,vcodec:h264,acodec:aac'  # 사이트 영상은 1080p까지: 4K는 프레임 이동이 느려짐 (세로 영상은 짧은 변 기준)
YTDL = {'ytdl_format': 'bv*+ba/b', 'ytdl_raw_options': f'format-sort=[{YTDL_SORT}]'}
YOUTUBE = re.compile(r'https?://(?:(?:www|m)\.)?(?:youtube\.com/(?:watch\?|live/|(?:@|c/|channel/|user/)[^/]+/live)|youtu\.be/)')
LIVE_MAX = 100000  # shortcut: 라이브에서 불러오는 조각 수 상한 (2초 조각이면 55시간), 더 긴 방송은 최근 것만. 목록이 더 길면 엔진이 버거움
# live_start_index=0: 라이브 목록의 시각을 늘 첫 조각 기준으로 (재생과 내보내기가 같은 시각을 가리킴). 나머지: 송출이 멈춰도 끝내지 않고 기다림
LIVE_OPT = 'live_start_index=0,max_reload=1000000,m3u8_hold_counters=1000000'
CHZZK = re.compile(r'https?://(?:m\.)?chzzk\.naver\.com/(video|live)/(\w+)')
REPO = 'sbk283/frame-player'  # 새 버전 확인 (GitHub 릴리즈)


def data_dir(base=None):
    """설정·이어 보기 기록을 둘 곳: 실행 파일 옆 data 폴더 (폴더째 들고 다니면 설정도 따라감).
    Program Files처럼 쓸 수 없는 곳이면 %APPDATA%\\FramePlayer."""
    if base is None:
        base = os.path.dirname(sys.executable if getattr(sys, 'frozen', False) else os.path.abspath(__file__))
    d = os.path.join(base, 'data')
    try:
        os.makedirs(d, exist_ok=True)
        test = os.path.join(d, '.쓰기-확인')
        open(test, 'w').close()
        os.remove(test)
        return d
    except OSError:
        return OLD_APPDIR
SHOTS = os.path.join(os.path.expanduser('~'), 'Pictures', 'FramePlayer')
VIDEO_EXT = ('.mp4', '.mkv', '.avi', '.mov', '.wmv', '.flv', '.webm', '.m4v', '.ts', '.m2ts', '.mts',
             '.mpg', '.mpeg', '.3gp', '.ogv', '.vob', '.asf', '.rmvb', '.divx')
SUB_EXT = '*.srt *.smi *.ass *.ssa *.vtt *.sub *.sup *.idx'
BG, HOVER, FG, DIM, ACCENT = '#181818', '#333333', '#eeeeee', '#9a9a9a', '#ff6a3d'
UI, ICON, MONO = ('Malgun Gothic', 10), ('Segoe UI Symbol', 12), ('Consolas', 11)
IDLE = ('영상을 여기로 끌어다 놓거나, 화면을 클릭해서 여세요\n유튜브 등 동영상 링크는 복사한 뒤 Ctrl+V\n'
        '오른쪽 클릭: 메뉴 · F5: 환경 설정 · F1: 단축키')

# ---- 환경 설정: PotPlayer 환경 설정(F5)의 이름과 기본 동작을 따름 ----
ONTOP = {'never': '사용 안 함', 'always': '항상 위에', 'playing': '재생 시 항상 위에', 'fullscreen': '전체 화면 시 항상 위에'}
END_ACTION = {'stop': '정지 (마지막 장면 유지)', 'next': '다음 파일 재생', 'loop': '현재 파일 반복',
              'close': '미디어 닫기', 'quit': '프로그램 종료'}
SETTINGS = [  # (탭, 키, 이름, 종류, 기본값, 선택지/범위)
    ('기본', 'ontop', '항상 위에', 'choice', 'never', ONTOP),
    ('기본', 'remember_geometry', '다음 실행 시 창 크기/위치 기억', 'bool', True, None),
    ('기본', 'window_size', '재생 시 창 크기', 'choice', '1',
     {'keep': '현재 크기 유지', '0.5': '영상의 0.5배', '1': '영상 원본 크기', '1.5': '영상의 1.5배', '2': '영상의 2배'}),
    ('기본', 'osd', '화면에 메시지 표시 (OSD)', 'bool', True, None),
    ('기본', 'check_update', '시작할 때 새 버전 확인', 'bool', True, None),
    ('재생', 'resume', '재생 위치 기억 (이어 보기)', 'choice', 'ask',
     {'ask': '열 때마다 물어보기 (팝업)', 'always': '항상 이어서 보기', 'never': '사용 안 함 (처음부터)'}),
    ('재생', 'autoplay', '파일을 열면 바로 재생 (끄면 첫 장면에서 정지)', 'bool', True, None),
    ('재생', 'end_action', '재생 완료 동작', 'choice', 'stop', END_ACTION),
    ('재생', 'seek1', '← / → 이동 시간 (초)', 'num', 5, (1, 3600)),
    ('재생', 'seek2', 'Ctrl+← / → 이동 시간 (초)', 'num', 30, (1, 3600)),
    ('재생', 'seek3', 'Shift+← / → 이동 시간 (초)', 'num', 60, (1, 3600)),
    ('재생', 'seek4', 'Ctrl+Alt+← / → 이동 시간 (초)', 'num', 300, (1, 3600)),
    ('재생', 'keyframe_seek', '키프레임 단위로 이동 (빠르지만 정확한 시간 이동은 불가능)', 'bool', False, None),
    ('재생', 'speed_step', '재생 속도 조절 단위', 'choice', '0.1',
     {'0.05': '0.05배', '0.1': '0.1배', '0.25': '0.25배', '0.5': '0.5배'}),
    ('영상', 'hwdec', '하드웨어 가속 (DXVA) 사용', 'bool', True, None),
    ('영상', 'brightness', '명도 (W / E)', 'slider', 0, (-100, 100)),
    ('영상', 'contrast', '대비 (R / T)', 'slider', 0, (-100, 100)),
    ('영상', 'saturation', '채도 (Y / U)', 'slider', 0, (-100, 100)),
    ('영상', 'hue', '색상 (I / O)', 'slider', 0, (-100, 100)),
    ('소리', 'remember_volume', '시작 시 마지막 볼륨 사용', 'bool', True, None),
    ('소리', 'volume_max', '최대 볼륨 (증폭)', 'choice', '130', {'100': '100%', '130': '130%', '150': '150%', '200': '200%'}),
    ('소리', 'pitch', '재생 속도를 바꿔도 음 높이 유지', 'bool', True, None),
    ('소리', 'audio_device', '소리 출력 장치', 'device', 'auto', None),
    ('소리', 'alang', '소리 언어 우선 순위 (예: kor,jpn,eng)', 'text', '', None),
    ('자막', 'sub_auto', '자막 자동 열기', 'choice', 'fuzzy',
     {'fuzzy': '파일명이 비슷한 자막', 'exact': '파일명이 정확히 일치하는 자막만', 'no': '사용 안 함'}),
    ('자막', 'slang', '자막 언어 우선 순위 (예: kor,eng)', 'text', 'kor,ko', None),
    ('자막', 'sub_font', '글꼴', 'text', 'Malgun Gothic', None),
    ('자막', 'sub_size', '글꼴 크기', 'slider', 42, (16, 100)),
    ('자막', 'sub_bold', '굵게 (Alt+B)', 'bool', False, None),
    ('자막', 'sub_pos', '세로 위치 (100 = 맨 아래, Alt+↑ / ↓)', 'slider', 100, (0, 150)),
    ('캡처', 'shot_dir', '캡처 폴더', 'dir', SHOTS, None),
    ('캡처', 'shot_format', '이미지 형식', 'choice', 'png', {'png': 'PNG (무손실)', 'jpg': 'JPG', 'webp': 'WebP'}),
    ('캡처', 'shot_subs', '자막도 같이 캡처', 'bool', False, None),
    ('마우스', 'click', '왼쪽 버튼 한 번 클릭', 'choice', 'pause', {'pause': '재생/일시 정지', 'none': '아무것도 안 함'}),
    ('마우스', 'dblclick', '왼쪽 버튼 두 번 클릭', 'choice', 'fullscreen', {'fullscreen': '전체 화면', 'none': '아무것도 안 함'}),
    ('마우스', 'wheel', '휠 위로 / 아래로', 'choice', 'volume',
     {'volume': '소리 크게 / 작게', 'seek': '앞 / 뒤로 이동 (← / → 시간만큼)', 'frame': '이전 / 다음 프레임'}),
]
DEFAULTS = {k: d for _, k, _, _, d, _ in SETTINGS}
MPV_OPT = {  # 설정 키 → (mpv 속성, 변환)
    'osd': ('osd-level', lambda v: 1 if v else 0),
    'resume': ('resume-playback', lambda v: v != 'never'),
    'end_action': ('loop-file', lambda v: 'inf' if v == 'loop' else 'no'),
    'keyframe_seek': ('hr-seek', lambda v: 'no' if v else 'yes'),
    'hwdec': ('hwdec', lambda v: 'auto-safe' if v else 'no'),
    'brightness': ('brightness', int), 'contrast': ('contrast', int), 'saturation': ('saturation', int), 'hue': ('hue', int),
    'volume_max': ('volume-max', float), 'pitch': ('audio-pitch-correction', bool),
    'audio_device': ('audio-device', str), 'alang': ('alang', str), 'slang': ('slang', str),
    'sub_auto': ('sub-auto', str), 'sub_font': ('sub-font', str), 'sub_size': ('sub-font-size', int),
    'sub_bold': ('sub-bold', bool), 'sub_pos': ('sub-pos', int),
    'shot_dir': ('screenshot-dir', str), 'shot_format': ('screenshot-format', str),
}
READ_BACK = ('brightness', 'contrast', 'saturation', 'hue', 'sub_pos', 'sub_bold')  # 단축키로도 바뀌어서 끌 때 mpv에서 읽어 저장


def o(cmd, text, bar=False):
    """mpv 기본 화면 메시지는 영어라서 끄고(no-osd) 한글 메시지를 대신 띄움. bar=True면 음량 막대는 남김."""
    return f'{"osd-bar" if bar else "no-osd"} {cmd}; show-text "{text}"'


def is_url(s):
    return re.match(r'[a-z][a-z0-9+.-]*://', s or '', re.I) is not None


def http_get(url, **headers):
    return urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0', **headers}), timeout=15)


def ytdl_info(p):
    """mpv가 yt-dlp로 지금 링크를 열었으면 그 결과 (dict), 아니면 None"""
    try:  # python-mpv에 이 속성을 읽는 공개 함수가 없어 내부 함수를 씀
        d = json.loads(p._get_property('user-data/mpv/ytdl/json-subprocess-result')['stdout'])
        return d if d.get('original_url') == p.path else None  # 앞서 연 다른 링크의 결과가 남아 있을 수 있음
    except Exception:
        return None


def q(v):  # loadfile 옵션 값: 쉼표·괄호가 들어 있어도 한 덩어리로 읽히게 (길이는 바이트 수)
    return f'%{len(v.encode())}%{v}'


class YtLive:
    """유튜브 라이브를 방송 시작부터 통째로 보게 해 주는, 이 PC 안에서만 도는 작은 웹 서버.
    유튜브는 라이브의 영상(v)과 소리(a)를 몇 초짜리 조각(sq=0, 1, 2…)으로 보관함. 조각을 모두 적은 재생 목록(HLS)을
    엔진에 주고, 엔진이 조각을 달라고 하면 유튜브에서 받는 대로 전해 줌. 엔진이 목록을 다시 읽을 때마다 새로 나온 조각이 붙음.
    shortcut: 서버는 프로그램이 끝날 때까지 둠 (내보내는 중일 수 있어서). 라이브를 수백 개 열면 그때 정리"""

    def __init__(self, link):
        self.link, self.lock, self.src = link, threading.RLock(), None
        self.last, self.asked, self.grew, self.ended, self.rest = -1, 0, time.time(), False, 5
        self.look_up()
        if not self.src:  # 라이브가 아님
            return
        self.update()
        for hours in (120, 48, 24, 12, 6, 3, 1):  # 유튜브는 조각을 일주일쯤 보관함 (2026-12 확인). 덜 보관하는 방송이면 있는 데까지만
            self.first = max(0, self.last - min(LIVE_MAX, int(hours * 3600 / self.dur)))
            try:
                self.get('v', self.first, end=0).close()
                break
            except urllib.error.HTTPError:
                pass
        import http.server, secrets
        live, token = self, secrets.token_hex(8)  # 주소에 임의의 값: 웹 페이지나 다른 프로그램이 짐작해서 쓰지 못하게

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = 'HTTP/1.1'

            def do_GET(self):
                m = re.fullmatch(rf'/{token}/(?:(live|[va])\.m3u8|([va])/(\d+)\.mp4)', self.path)
                parts = iter(()) if not m else iter([live.playlist(m[1]).encode()]) if m[1] else live.fetch(m[2], m[3])
                self.close_connection = True
                try:
                    part = next(parts, None)
                    if part is None:
                        return self.send_error(404)
                    self.send_response(200)
                    self.send_header('Transfer-Encoding', 'chunked')  # 유튜브도 크기를 모르는 채 보내기 시작할 때가 있음: 나눠 보내고 끝을 알림
                    self.send_header('Connection', 'close')
                    self.end_headers()
                    while part:
                        self.wfile.write(b'%x\r\n%s\r\n' % (len(part), part))
                        part = next(parts, None)
                    self.wfile.write(b'0\r\n\r\n')
                except OSError:  # 엔진이 받다가 끊음(다른 위치로 이동), 또는 끝내 다 못 받음(끝 표시 없이 닫아 엔진이 알게 함)
                    pass

            def log_message(self, *a):  # exe에는 stderr가 없음
                pass
        srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.url = f'http://127.0.0.1:{srv.server_port}/{token}/live.m3u8'

    def look_up(self):  # 조각 주소 알아내기. 주소는 몇 시간 뒤 만료되므로 그때 다시 부름
        import subprocess
        self.looked = time.time()
        r = subprocess.run([YTDLP, '--no-config', '--no-playlist', '--live-from-start', '-S', YTDL_SORT, '-f', 'bv+ba',
                            '--print', '%(.{id,title,live_status})j', '--print', '%(requested_formats.:.{url,target_duration})j',
                            self.link], capture_output=True, timeout=30, creationflags=0x08000000)
        info, (v, a) = [json.loads(x) for x in r.stdout.splitlines()[:2]]
        self.status = info['live_status']  # is_live: 방송 중, post_live: 막 끝나서 유튜브가 아직 다시보기로 만드는 중
        if self.status in ('is_live', 'post_live'):
            self.src, self.dur = {'v': v['url'], 'a': a['url']}, float(v['target_duration'])
            self.expire = int(re.search(r'[?&]expire=(\d+)', v['url'])[1])
            self.title, self.link = info['title'], 'https://www.youtube.com/watch?v=' + info['id']  # 채널의 /live 주소는 나중에 다른 방송이 될 수 있음

    def segment(self, track, n=None):
        with self.lock:
            now = time.time()
            if now > self.expire - 60 and now - self.looked > self.rest:  # 계속 거절당하면 점점 뜸하게 (5초 → 1분)
                self.rest = min(self.rest * 2, 60)
                self.look_up()
            return self.src[track] + (f'&sq={n}' if n is not None else '')

    def get(self, track, n=None, start=0, end=''):
        try:
            r = http_get(self.segment(track, n), Range=f'bytes={start}-{end}')
        except urllib.error.HTTPError as ex:
            if ex.code == 403:  # 주소가 예정보다 일찍 만료됨 (멀쩡한 주소도 드물게 거절함): 다음번에 새로 알아냄
                self.expire = 0
            raise
        self.rest = 5
        return r

    def fetch(self, track, n):
        """조각의 내용을 받는 대로 내보냄. 인터넷이 끊기면 1분쯤 기다리며 끊긴 곳부터 이어 받음
        (바로 못 준다고 하면 엔진이 그 조각을 건너뛰어서 한참 뒤로 넘어가 버림)"""
        sent = 0
        for _ in range(60):
            try:
                r = self.get(track, n, sent)
                if sent and r.status != 206:  # 이어 받기를 무시하고 처음부터 보내 줌: 그대로 이으면 화면이 깨짐
                    raise OSError
                size = r.headers['Content-Length']
                end = sent + int(size) if size else 0
                while part := r.read(65536):
                    sent += len(part)
                    yield part
                if sent >= end:  # 크기를 모르고 받을 때(0)는, 중간에 끊기면 read가 오류를 내므로 여기까지 오면 다 받은 것
                    return
            except urllib.error.HTTPError as ex:
                if ex.code == 404:  # 유튜브에서 지워진 조각
                    return
            except Exception:  # 인터넷이 끊김
                pass
            time.sleep(1)
        raise OSError('조각을 다 받지 못함')

    def update(self):  # 가장 새 조각 번호 확인 (영상·소리 목록이 잇따라 물으므로 2초 안에는 다시 묻지 않음)
        with self.lock:
            now = time.time()
            if now - self.asked < 2:
                return
            self.asked = now
            r = self.get('v', end=0)
            r.close()
            n = int(r.headers['X-Head-Seqnum'])
            if n > self.last:
                self.last, self.grew = n, now
            elif now - max(self.grew, self.looked) > 60:  # 새 조각이 1분째 없음: 끝난 건지, 방송하는 쪽이 잠깐 끊긴 건지 확인
                try:
                    self.look_up()
                except Exception:  # 끝나고 비공개로 바뀌는 방송도 있음
                    pass
            self.ended = self.status != 'is_live' or now - self.grew > 300

    def playlist(self, name):
        if name == 'live':
            return ('#EXTM3U\n#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="a",NAME="a",DEFAULT=YES,AUTOSELECT=YES,URI="a.m3u8"\n'
                    '#EXT-X-STREAM-INF:BANDWIDTH=8000000,AUDIO="a"\nv.m3u8\n')
        try:
            self.update()
        except Exception:  # 인터넷이 끊김: 아는 데까지만 줌 (못 준다고 하면 엔진이 재생을 끝내 버림)
            pass
        # 첫 조각은 1초 길게 적음: 실제 조각 시각이 조금 어긋나도 찾는 장면보다 앞에서 읽기 시작해 정확한 프레임에 섬
        lines = ['#EXTM3U', '#EXT-X-VERSION:7', f'#EXT-X-TARGETDURATION:{math.ceil(self.dur) + 1}', '#EXT-X-PLAYLIST-TYPE:EVENT',
                 f'#EXT-X-MEDIA-SEQUENCE:{self.first}', f'#EXTINF:{self.dur + 1},', f'{name}/{self.first}.mp4']
        lines += [f'#EXTINF:{self.dur},\n{name}/{n}.mp4' for n in range(self.first + 1, self.last + 1)]
        if self.ended:  # 방송이 다시 이어지면 실시간 버튼으로 계속 볼 수 있음
            lines.append('#EXT-X-ENDLIST')
        return '\n'.join(lines) + '\n'


def chzzk(url):
    """치지직 다시보기·라이브의 (HLS 주소, 제목, 라이브인지). 치지직이 공개하는 재생 정보를 직접 읽음.
    방송이 끝나면 바로 올라오는 '라이브 되감기' 다시보기는 yt-dlp가 아직 못 읽음. 재생 정보가 없으면 None (yt-dlp에 맡김)"""
    kind, key = CHZZK.match(url).groups()
    api, field, title = {'video': (f'v2/videos/{key}', 'liveRewindPlaybackJson', 'videoTitle'),
                         'live': (f'v3/channels/{key}/live-detail', 'livePlaybackJson', 'liveTitle')}[kind]
    c = json.load(http_get('https://api.chzzk.naver.com/service/' + api))['content']
    if not c.get(field) or c.get('status') == 'CLOSE':
        return None
    hls = next(x for x in json.loads(c[field])['media'] if x['mediaId'] == 'HLS')
    return hls['path'], c.get(title) or url, kind == 'live'


def newer(tag, cur=VERSION):  # 'v1.10.0' 이 cur보다 새 버전인지
    def v(x):
        return tuple(int(n) for n in re.findall(r'\d+', x)[:3])
    return v(tag) > v(cur)


def hm(sec):
    return f'{int(sec // 3600)}시간 {int(sec % 3600 // 60)}분'


def yn(prop, on, off):
    return f'${{?{prop}==yes:{on}}}${{?{prop}==no:{off}}}'


def keymap(c):
    """PotPlayer 기본 단축키. (mpv 키, mpv 명령, 단축키 목록에 보일 (키, 설명) 또는 None)"""
    s1, s2, s3, s4, sp, m = c['seek1'], c['seek2'], c['seek3'], c['seek4'], float(c['speed_step']), 'script-message fp '
    return [
        ('재생', [
            ('SPACE', o('cycle pause', yn('pause', '일시 정지', '재생')), ('Space · 화면 클릭', '재생 / 일시 정지')),
            ('d', 'frame-back-step', ('D / F', '이전 / 다음 프레임 (탐색바 위에서 휠도 가능)')),
            ('f', 'frame-step', None),
            ('LEFT', f'seek -{s1}', ('← / →', f'{s1}초 뒤로 / 앞으로')), ('RIGHT', f'seek {s1}', None),
            ('Ctrl+LEFT', f'seek -{s2}', ('Ctrl+← / →', f'{s2}초 뒤로 / 앞으로')), ('Ctrl+RIGHT', f'seek {s2}', None),
            ('Shift+LEFT', f'seek -{s3}', ('Shift+← / →', f'{s3}초 뒤로 / 앞으로')), ('Shift+RIGHT', f'seek {s3}', None),
            ('Ctrl+Alt+LEFT', f'seek -{s4}', ('Ctrl+Alt+← / →', f'{s4}초 뒤로 / 앞으로')),
            ('Ctrl+Alt+RIGHT', f'seek {s4}', None),
            ('BS', 'seek 0 absolute', ('Backspace', '처음으로')),
            ('Ctrl+BS', 'seek 50 absolute-percent', ('Ctrl+Backspace', '중간으로')),
            ('Shift+BS', 'seek -30 absolute', ('Shift+Backspace', '끝에서 30초 전으로')),
            ('g', m + 'goto', ('G', '이동할 위치 직접 입력 (시간 또는 #프레임 번호)')),
            ('x', o(f'add speed -{sp}', '재생 속도 ${speed}배'), ('X / C', f'재생 속도 {sp}배 느리게 / 빠르게')),
            ('c', o(f'add speed {sp}', '재생 속도 ${speed}배'), None),
            ('z', m + 'speed-toggle', ('Z', '기본 / 이전 속도')),
            ('PGUP', m + 'prev', ('PgUp / PgDn', '이전 / 다음 파일')), ('PGDWN', m + 'next', None),
            ('Ctrl+Alt+a', m + 'end-action', ('Ctrl+Alt+A', '재생 완료 동작 순차 선택')),
        ]),
        ('구간 반복', [
            ('[', o('set ab-loop-a ${=time-pos}', '구간 반복 시작 ${?ab-loop-a==no:없음}${!ab-loop-a==no:${ab-loop-a}}'),
             ('[ / ]', '시작 / 끝 위치 설정')),
            (']', o('set ab-loop-b ${=time-pos}', '구간 반복 끝 ${?ab-loop-b==no:없음}${!ab-loop-b==no:${ab-loop-b}}'), None),
            ('{', o('set ab-loop-a no', '구간 반복 시작 위치 해제'), ('Shift+[ / Shift+]', '시작 / 끝 위치 해제')),
            ('}', o('set ab-loop-b no', '구간 반복 끝 위치 해제'), None),
            ('\\', m + 'ab-toggle', ('\\', '구간 반복 사용 / 해제')),
        ]),
        ('자막', [
            (',', o('add sub-delay 0.5', '자막 싱크 ${sub-delay}'), (', / .', '자막 싱크 0.5초 느리게 / 빠르게')),
            ('.', o('add sub-delay -0.5', '자막 싱크 ${sub-delay}'), None),
            ('/', o('set sub-delay 0', '자막 싱크 초기화'), ('/', '자막 싱크 초기화')),
            ('HOME', 'sub-seek -1', ('Home / End', '이전 / 다음 자막 위치로')), ('END', 'sub-seek 1', None),
            ('Ctrl+HOME', 'sub-seek 0', ('Ctrl+Home', '현재 자막 시작 위치로')),
            ('l', m + 'menu-sub', ('L', '자막 선택')),
            ('Alt+l', o('cycle sub', '${?sid==no:자막 없음}${!sid==no:자막 ${=sid}번}'), ('Alt+L', '자막 순차 선택')),
            ('Alt+h', o('cycle sub-visibility', yn('sub-visibility', '자막 보이기', '자막 숨기기')),
             ('Alt+H', '자막 보이기 / 숨기기')),
            ('Alt+o', m + 'open-sub', ('Alt+O', '자막 열기')),
            ('Alt+b', o('cycle sub-bold', yn('sub-bold', '자막 굵게', '자막 보통 굵기')), ('Alt+B', '자막 굵게')),
            ('Alt+PGUP', o('add sub-scale 0.1', '자막 크기 ${sub-scale}배'), ('Alt+PgUp / PgDn', '자막 글꼴 크게 / 작게')),
            ('Alt+PGDWN', o('add sub-scale -0.1', '자막 크기 ${sub-scale}배'), None),
            ('Alt+UP', o('add sub-pos -1', '자막 위치 ${sub-pos}'), ('Alt+↑ / ↓', '자막 위로 / 아래로')),
            ('Alt+DOWN', o('add sub-pos 1', '자막 위치 ${sub-pos}'), None),
            ('Alt+HOME', o('set sub-pos 100', '자막 기본 위치'), ('Alt+Home', '자막 기본 위치')),
        ]),
        ('소리', [
            ('UP', o('add volume 5', '소리 ${volume}%', bar=True), ('↑ / ↓', '소리 크게 / 작게')),
            ('DOWN', o('add volume -5', '소리 ${volume}%', bar=True), None),
            ('m', o('cycle mute', yn('mute', '음소거', '음소거 해제')), ('M', '음소거')),
            ('a', m + 'menu-audio', ('A', '소리 선택')),
            ('Alt+a', o('cycle audio', '${?aid==no:소리 없음}${!aid==no:소리 ${=aid}번}'), ('Alt+A', '소리 순차 선택')),
            ('<', o('add audio-delay 0.05', '소리 싱크 ${audio-delay}'), ('Shift+, / .', '소리 싱크 0.05초 느리게 / 빠르게')),
            ('>', o('add audio-delay -0.05', '소리 싱크 ${audio-delay}'), None),
            ('?', o('set audio-delay 0', '소리 싱크 초기화'), ('Shift+/', '소리 싱크 초기화')),
        ]),
        ('영상', [
            ('q', m + 'video-reset', ('Q', '영상 속성 초기화')),
            ('w', o('add brightness -1', '명도 ${brightness}'), ('W / E', '명도 1% 감소 / 증가')),
            ('e', o('add brightness 1', '명도 ${brightness}'), None),
            ('r', o('add contrast -1', '대비 ${contrast}'), ('R / T', '대비 1% 감소 / 증가')),
            ('t', o('add contrast 1', '대비 ${contrast}'), None),
            ('y', o('add saturation -1', '채도 ${saturation}'), ('Y / U', '채도 1% 감소 / 증가')),
            ('u', o('add saturation 1', '채도 ${saturation}'), None),
            ('i', o('add hue -1', '색상 ${hue}'), ('I / O', '색상 1% 감소 / 증가')),
            ('o', o('add hue 1', '색상 ${hue}'), None),
            ('Alt+k', o('cycle-values video-rotate 90 180 270 0', '회전 ${video-rotate}°'), ('Alt+K', '영상 회전 순차 선택')),
            ('Ctrl+z', o('vf toggle hflip', '좌우 반전'), ('Ctrl+Z', '좌우 반전')),
            ('Ctrl+p', o('vf toggle vflip', '상하 반전'), ('Ctrl+P', '상하 반전')),
            ('Ctrl+F6', o('cycle-values video-aspect-override 16:9 4:3 2.35:1 -1', '화면 비율 '
                          '${?video-aspect-override==Original:원본}${!video-aspect-override==Original:${video-aspect-override}}'),
             ('Ctrl+F6', '화면 비율 순차 선택')),
            ('Ctrl+i', o('cycle deinterlace', '디인터레이스 ${?deinterlace==yes:켬}${?deinterlace==no:끔}${?deinterlace==auto:자동}'),
             ('Ctrl+I', '디인터레이스 켬 / 자동 / 끔')),
            ('TAB', 'script-binding stats/display-stats-toggle', ('Tab', '화면 위에 재생 정보 보기 (mpv 기본, 영어)')),
        ]),
        ('캡처', [
            ('Ctrl+e', m + 'shot', ('Ctrl+E', '현재 화면 바로 캡처 (원본 크기)')),
            ('Ctrl+c', m + 'copy', ('Ctrl+C', '현재 화면 복사 (원본 크기)')),
            ('Alt+c', m + 'export', ('Alt+C', '구간 내보내기 ([ ]로 정한 구간을 파일로 자르기)')),
        ]),
        ('창', [
            ('ENTER', m + 'fullscreen', ('Enter · 화면 더블클릭', '전체 화면')), ('Alt+ENTER', m + 'fullscreen', None),
            ('ESC', m + 'exit-fs', ('Esc', '전체 화면 해제')),
            ('Ctrl+t', m + 'ontop', ('Ctrl+T', '항상 위에 순차 선택')),
            ('1', m + 'size 0.5', ('1 / 2 / 3 / 4', '창 크기: 영상의 0.5 / 1 / 1.5 / 2배')),
            ('2', m + 'size 1', None), ('3', m + 'size 1.5', None), ('4', m + 'size 2', None),
            ('6', m + 'maximize', ('6', '최대화 / 복원')),
        ]),
        ('파일 · 기타', [
            ('Ctrl+o', m + 'open', ('Ctrl+O, F3', '파일 열기')), ('F3', m + 'open', None),
            ('F2', m + 'open-folder', ('F2', '폴더 열기')),
            ('Ctrl+u', m + 'open-url', ('Ctrl+U', '주소(링크) 열기: 유튜브 등 사이트 주소도 됨')),
            ('Ctrl+v', m + 'paste', ('Ctrl+V', '복사해 둔 동영상 링크 바로 열기')),
            ('Ctrl+y', m + 'menu-recent', ('Ctrl+Y', '최근 파일')),
            ('F4', 'stop', ('F4', '닫기')),
            ('F5', m + 'settings', ('F5', '환경 설정')),
            ('F1', m + 'help', ('F1', '단축키 목록')),
        ]),
    ]


VK = {0x08: 'BS', 0x09: 'TAB', 0x0D: 'ENTER', 0x1B: 'ESC', 0x20: 'SPACE', 0x21: 'PGUP', 0x22: 'PGDWN', 0x23: 'END',
      0x24: 'HOME', 0x25: 'LEFT', 0x26: 'UP', 0x27: 'RIGHT', 0x28: 'DOWN', 0x2D: 'INS', 0x2E: 'DEL',
      0xBA: ';', 0xBB: '=', 0xBC: ',', 0xBD: '-', 0xBE: '.', 0xBF: '/', 0xDB: '[', 0xDC: '\\', 0xDD: ']', 0xDE: "'"}
# mpv는 글자 키의 Shift를 버리므로(Shift+[ == [) Shift 누른 문장부호는 실제로 찍히는 글자로 부름
SHIFTED = {',': '<', '.': '>', '/': '?', '[': '{', ']': '}', '\\': '|', ';': ':', "'": '"', '=': '+', '-': '_'}


def tk_to_mpv(keycode, state):
    # Windows 가상키 코드로 읽어 한글 입력 상태·Caps Lock과 무관하게 동작. tk 수식키: Shift 0x1, Ctrl 0x4, Alt 0x20000
    if 0x41 <= keycode <= 0x5A or 0x30 <= keycode <= 0x39:
        k = chr(keycode).lower()
    elif 0x70 <= keycode <= 0x7B:
        k = f'F{keycode - 0x6F}'
    else:
        k = VK.get(keycode)
    if not k:
        return None
    shift = state & 0x1
    if shift and k in SHIFTED:
        k, shift = SHIFTED[k], 0
    return ('Ctrl+' if state & 0x4 else '') + ('Alt+' if state & 0x20000 else '') + ('Shift+' if shift else '') + k


def hook_drop(hwnd, on_files):
    """창에 파일 끌어다 놓기(WM_DROPFILES) 받기. 반환값(콜백)을 살려 둬야 함."""
    W, u, sh = ctypes.wintypes, ctypes.windll.user32, ctypes.windll.shell32
    proc_t = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, W.HWND, W.UINT, W.WPARAM, W.LPARAM)
    u.CallWindowProcW.argtypes = [ctypes.c_void_p, W.HWND, W.UINT, W.WPARAM, W.LPARAM]
    u.CallWindowProcW.restype = ctypes.c_ssize_t
    u.SetWindowLongPtrW.argtypes = [W.HWND, ctypes.c_int, ctypes.c_void_p]
    u.SetWindowLongPtrW.restype = ctypes.c_void_p
    sh.DragQueryFileW.argtypes = [ctypes.c_void_p, W.UINT, W.LPWSTR, W.UINT]
    sh.DragFinish.argtypes = [ctypes.c_void_p]

    def proc(h, msg, wp, lp):
        if msg != 0x233:  # WM_DROPFILES
            return u.CallWindowProcW(old, h, msg, wp, lp)
        files = []
        for i in range(sh.DragQueryFileW(wp, 0xFFFFFFFF, None, 0)):
            buf = ctypes.create_unicode_buffer(sh.DragQueryFileW(wp, i, None, 0) + 1)
            sh.DragQueryFileW(wp, i, buf, len(buf))
            files.append(buf.value)
        sh.DragFinish(wp)
        on_files(files)
        return 0
    cb = proc_t(proc)
    old = u.SetWindowLongPtrW(hwnd, -4, ctypes.cast(cb, ctypes.c_void_p))  # GWLP_WNDPROC
    sh.DragAcceptFiles(hwnd, True)
    return cb


def frame_dib(res):
    """mpv screenshot-raw(bgr0) → 클립보드용 CF_DIB 바이트 (아래 줄부터, 알파 255)."""
    if res['format'] != 'bgr0':
        raise ValueError('지원하지 않는 형식: ' + res['format'])
    w, h, stride, data = res['w'], res['h'], res['stride'], res['data']
    rows = bytearray(b''.join(data[y * stride:y * stride + w * 4] for y in range(h - 1, -1, -1)))
    rows[3::4] = b'\xff' * (w * h)
    return struct.pack('<IiiHHIIiiII', 40, w, h, 1, 32, 0, len(rows), 0, 0, 0, 0) + bytes(rows)


def set_clipboard_dib(dib):
    k, u = ctypes.windll.kernel32, ctypes.windll.user32
    k.GlobalAlloc.restype = k.GlobalLock.restype = ctypes.c_void_p
    k.GlobalLock.argtypes = k.GlobalUnlock.argtypes = k.GlobalFree.argtypes = [ctypes.c_void_p]
    u.SetClipboardData.argtypes, u.SetClipboardData.restype = [ctypes.c_uint, ctypes.c_void_p], ctypes.c_void_p
    h = k.GlobalAlloc(0x2, len(dib))  # GMEM_MOVEABLE
    ptr = h and k.GlobalLock(h)
    if not ptr:
        if h:
            k.GlobalFree(h)
        raise MemoryError('클립보드 메모리 부족')
    ctypes.memmove(ptr, dib, len(dib))
    k.GlobalUnlock(h)
    if not u.OpenClipboard(None):
        k.GlobalFree(h)
        raise OSError('클립보드를 열 수 없음')
    try:
        u.EmptyClipboard()
        if not u.SetClipboardData(8, h):  # CF_DIB, 성공하면 메모리는 클립보드 소유
            k.GlobalFree(h)
            raise OSError('클립보드에 넣지 못함')
    finally:
        u.CloseClipboard()


def load_cfg(path):
    cfg = dict(DEFAULTS, volume=100.0, geometry='', recent=[])
    try:
        with open(path, encoding='utf-8') as f:
            saved = json.load(f)
    except (OSError, ValueError):
        return cfg
    choices = {k: x for _, k, _, kind, _, x in SETTINGS if kind == 'choice'}
    ranges = {k: x for _, k, _, kind, _, x in SETTINGS if kind in ('num', 'slider')}
    for k, v in saved.items() if isinstance(saved, dict) else ():
        num = isinstance(v, (int, float)) and not isinstance(v, bool)
        same = type(v) is type(cfg.get(k)) or (num and isinstance(cfg.get(k), (int, float)) and not isinstance(cfg.get(k), bool))
        if k in cfg and same and (k not in choices or v in choices[k]) and (
                k not in ranges or ranges[k][0] <= v <= ranges[k][1]):  # 직접 고친 설정 파일도 안전하게 (형식 먼저 확인)
            cfg[k] = v
    cfg['recent'] = [r for r in cfg['recent'] if isinstance(r, str) and '://' not in r][:10]  # 주소는 토큰이 있을 수 있음
    return cfg


def parse_time(s):
    """'1:23.456', '00:01:23.456', '83.5' → 초. 형식이 틀리면 ValueError."""
    t = 0.0
    for part in s.strip().split(':'):
        t = t * 60 + float(part)
    if t < 0:
        raise ValueError(s)
    return t


def find_ffmpeg():  # 무손실 자르기용. exe 옆에 두거나 PATH에 있으면 씀
    import shutil
    for c in (os.path.join(HERE, 'ffmpeg.exe'), os.path.join(os.path.dirname(sys.executable), 'ffmpeg.exe')):
        if os.path.isfile(c):
            return c
    return shutil.which('ffmpeg')


# ---- 기본 앱(파일 연결) ----
# Windows는 프로그램이 스스로 기본 앱을 바꾸는 걸 막으므로, '연결 프로그램'으로 등록만 하고 고르는 건 사용자가 설정 화면에서 함.
# 전부 HKEY_CURRENT_USER라 관리자 권한이 필요 없고, 해제할 때는 여기서 넣은 것만 지움.
PROG_ID, REG_APP = 'FramePlayer.Video', 'FramePlayer'
CLASSES = r'Software\Classes'


def reg_put(path, name, value):
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_WRITE) as k:
        winreg.SetValueEx(k, name, 0, winreg.REG_SZ, value)


def reg_get(path, name=''):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as k:
            return winreg.QueryValueEx(k, name)[0]
    except OSError:
        return None


def reg_del_tree(path):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_ALL_ACCESS) as k:
            while True:
                try:
                    sub = winreg.EnumKey(k, 0)
                except OSError:
                    break
                reg_del_tree(fr'{path}\{sub}')
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, path)
    except FileNotFoundError:
        pass


def reg_del_value(path, name):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_SET_VALUE) as k:
            winreg.DeleteValue(k, name)
    except FileNotFoundError:
        pass


def open_command(exe):
    return f'"{exe}" "%1"'


def register_assoc(exe, exts=VIDEO_EXT, prog_id=PROG_ID, app=REG_APP):
    """exe를 동영상 '연결 프로그램'으로 등록하고 Windows 기본 앱 설정 화면에 나오게 함."""
    name, cmd, cap = os.path.basename(exe), open_command(exe), fr'Software\{app}\Capabilities'
    reg_put(fr'{CLASSES}\{prog_id}', '', '프레임 플레이어 동영상')
    reg_put(fr'{CLASSES}\{prog_id}\DefaultIcon', '', f'"{exe}",0')
    reg_put(fr'{CLASSES}\{prog_id}\shell\open\command', '', cmd)
    reg_put(fr'{CLASSES}\Applications\{name}', 'FriendlyAppName', '프레임 플레이어')
    reg_put(fr'{CLASSES}\Applications\{name}\shell\open\command', '', cmd)
    reg_put(cap, 'ApplicationName', '프레임 플레이어')
    reg_put(cap, 'ApplicationDescription', '1프레임 이동이 되는 동영상 플레이어')
    for e in exts:
        reg_put(fr'{CLASSES}\{e}\OpenWithProgids', prog_id, '')  # 이 확장자의 '연결 프로그램' 목록에 추가
        reg_put(fr'{CLASSES}\Applications\{name}\SupportedTypes', e, '')
        reg_put(fr'{cap}\FileAssociations', e, prog_id)
    reg_put(r'Software\RegisteredApplications', app, cap)
    ctypes.windll.shell32.SHChangeNotify(0x08000000, 0, None, None)  # 탐색기에 연결이 바뀌었다고 알림


def unregister_assoc(exe_name='FramePlayer.exe', exts=VIDEO_EXT, prog_id=PROG_ID, app=REG_APP):
    for e in exts:
        reg_del_value(fr'{CLASSES}\{e}\OpenWithProgids', prog_id)
    reg_del_tree(fr'{CLASSES}\{prog_id}')
    reg_del_tree(fr'{CLASSES}\Applications\{exe_name}')
    reg_del_tree(fr'Software\{app}')
    reg_del_value(r'Software\RegisteredApplications', app)
    ctypes.windll.shell32.SHChangeNotify(0x08000000, 0, None, None)


def natkey(s):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r'(\d+)', s)]


def fmt(t):
    h, r = divmod(max(t or 0, 0), 3600)
    m, s = divmod(r, 60)
    return f'{int(h):02d}:{int(m):02d}:{s:06.3f}'


class App:
    def __init__(self, root, cfg_file):
        self.root, self.cfg_file, self.cfg = root, cfg_file, load_cfg(cfg_file)
        self.fs, self.path, self.closed, self.q = False, '', False, queue.Queue()
        self.shown_title, self.loading, self.load_error, self.ytdl_updated = '', '', '', False
        self.live, self.live_link, self.live_ask, self.wait_ticks = None, '', False, 0  # 처음부터 담은 라이브(YtLive), 라이브의 원래 링크, 어디서부터 볼지 물을 차례
        self.topmost, self.prev_speed, self.ab_saved, self.fit_pending, self.play_ticks = False, None, None, None, 0
        self.dlg = self.helpw = self.menu = self.resume_dlg = self.export_dlg = self.export = None
        root.title('프레임 플레이어')
        root.iconbitmap(default=os.path.join(HERE, 'icon.ico'))
        root.geometry('1100x700')
        m = re.fullmatch(r'(\d+)x(\d+)\+(-?\d+)\+(-?\d+)', self.cfg['geometry'])
        ctypes.windll.user32.MonitorFromPoint.restype = ctypes.c_void_p
        # 저장된 위치가 지금 연결된 모니터 안일 때만 (보조 모니터를 뺐으면 기본 위치)
        if self.cfg['remember_geometry'] and m and ctypes.windll.user32.MonitorFromPoint(
                ctypes.wintypes.POINT(int(m[3]) + 40, int(m[4]) + 20), 0):
            root.geometry(self.cfg['geometry'])
        root.configure(bg='black')
        self.ctrl = tk.Frame(root, bg=BG)
        self.ctrl.pack(side='bottom', fill='x')
        self.video = tk.Frame(root, bg='black')
        self.video.pack(fill='both', expand=True)

        self.seek = tk.Canvas(self.ctrl, height=18, bg=BG, highlightthickness=0, cursor='hand2')
        self.seek.pack(fill='x', padx=10, pady=(6, 0))
        self.seek.bind('<Button-1>', lambda e: self.seek_to(e, 'absolute+exact'))
        self.seek.bind('<B1-Motion>', lambda e: self.seek_to(e, 'absolute+keyframes'))
        self.seek.bind('<ButtonRelease-1>', lambda e: self.seek_to(e, 'absolute+exact'))
        self.seek.bind('<MouseWheel>', lambda e: self.key('d' if e.delta > 0 else 'f'))
        row = tk.Frame(self.ctrl, bg=BG)
        row.pack(fill='x', padx=6, pady=(0, 6))
        self.tip = tk.Toplevel(root)
        self.tip.overrideredirect(True)
        self.tip.attributes('-topmost', True)
        self.tip.withdraw()
        self.tipl = tk.Label(self.tip, bg='#2b2b2b', fg=FG, font=UI, padx=6, pady=3)
        self.tipl.pack()

        self.btn(row, '열기', 'Ctrl+o', '파일 열기 (Ctrl+O) · 영상을 화면에 끌어다 놓아도 됩니다', font=UI)
        self.btn(row, '링크', 'Ctrl+u', '동영상 링크 열기 (Ctrl+U) · 유튜브 등 · 링크를 복사해 두고 Ctrl+V로 바로 열어도 됩니다', font=UI)
        self.live_btn = self.btn(row, '실시간', None, '실시간 갱신: 라이브를 지금까지 새로 불러와 방송 중인 장면으로 이동', font=UI, cmd=self.go_live)
        self.btn(row, '⏮', 'PGUP', '이전 파일 (PgUp)')
        self.btn(row, '⏪', 'LEFT', '뒤로 (←) · Ctrl/Shift/Ctrl+Alt+← 더 길게')
        self.btn(row, '◀ 1F', 'd', '이전 프레임 (D) · 탐색바 위에서 휠')
        self.play = self.btn(row, '▶', 'SPACE', '재생/일시정지 (Space · 화면 클릭)')
        self.btn(row, '1F ▶', 'f', '다음 프레임 (F) · 탐색바 위에서 휠')
        self.btn(row, '⏩', 'RIGHT', '앞으로 (→) · Ctrl/Shift/Ctrl+Alt+→ 더 길게')
        self.btn(row, '⏭', 'PGDWN', '다음 파일 (PgDn)')

        self.btn(row, '⛶', 'ENTER', '전체 화면 (Enter · 화면 더블클릭)', side='right')
        self.btn(row, '⚙', 'F5', '환경 설정 (F5) · 화면 오른쪽 클릭: 메뉴', side='right')
        self.pin = self.btn(row, '📌', None, '항상 위에 켜기/끄기 · Ctrl+T: 항상/재생 시/전체 화면 시 순차 선택',
                            side='right', cmd=self.toggle_ontop)
        self.btn(row, '?', 'F1', '단축키 목록 (F1)', side='right', font=UI)
        self.btn(row, '캡처', 'Ctrl+e', '현재 화면을 이미지로 저장 (Ctrl+E) · 복사는 Ctrl+C', side='right', font=UI)
        self.btn(row, '✂', 'Alt+c', '구간 내보내기: [ ]로 정한 구간을 파일로 자르기 (Alt+C)', side='right')
        self.ab = self.btn(row, 'A-B', None, '구간 반복: 누를 때마다 시작 → 끝 → 해제  ([ ] \\ 키)', side='right',
                           font=UI, cmd=self.ab_button)
        self.vol = tk.Canvas(row, width=70, height=18, bg=BG, highlightthickness=0, cursor='hand2')
        self.vol.pack(side='right', padx=(0, 8))
        for ev in ('<Button-1>', '<B1-Motion>'):
            self.vol.bind(ev, lambda e: setattr(self.p, 'volume', min(max(e.x / e.widget.winfo_width(), 0), 1)
                                                * float(self.cfg['volume_max'])))  # 막대 끝 = 최대 볼륨(증폭 포함)
        self.vol.bind('<MouseWheel>', lambda e: self.key('UP' if e.delta > 0 else 'DOWN'))
        self.vol.bind('<Enter>', lambda e: self.show_tip(e, '소리: 클릭·드래그·휠 · ↑/↓ 키'))
        self.vol.bind('<Leave>', lambda e: self.tip.withdraw())
        self.mute = self.btn(row, '🔊', 'm', '음소거 (M)', side='right')
        self.speed = self.btn(row, '1.00x', 'z', '재생 속도: X 느리게 · C 빠르게 · Z/클릭 기본·이전 속도 · 휠로 조절',
                              side='right', font=MONO)
        self.speed.bind('<MouseWheel>', lambda e: self.key('c' if e.delta > 0 else 'x'))
        # 시간·프레임 표시는 마지막에 배치: 창이 좁아지면 여기부터 잘리고 버튼은 남음. 너비 고정이라 숫자가 바뀌어도 안 흔들림
        self.time = tk.Label(row, text=f'{fmt(0)} / {fmt(0)}', bg=BG, fg=FG, font=MONO, padx=10)
        self.time.pack(side='left')
        self.frame = tk.Label(row, width=34, anchor='w', bg=BG, fg=DIM, font=MONO)
        self.frame.pack(side='left')

        root.update()
        watch_later = os.path.join(os.path.dirname(cfg_file), 'watch_later')  # 설정 파일과 같은 곳
        os.makedirs(watch_later, exist_ok=True)  # mpv는 상위 폴더까지 만들지 않음
        self.p = mpv.MPV(
            wid=str(self.video.winfo_id()), idle=True, force_window=True, keep_open=True,
            input_default_bindings=False, osd_font='Malgun Gothic', osd_font_size=30,
            screenshot_template='%F_%wH-%wM-%wS.%wT', watch_later_dir=watch_later,
            watch_later_options='start',  # 이어 보기는 위치만 (음량·속도는 파일마다 안 바뀌게)
            scripts=os.path.join(HERE, 'resume.lua'), **YTDL)
        for k in MPV_OPT:
            self.apply(k)
        if self.cfg['remember_volume']:
            self.p.volume = min(max(self.cfg['volume'], 0), float(self.cfg['volume_max']))
        self.bind_keys()
        # mpv 스레드 → tk 스레드로 넘김 (인자가 bytes로 옴)
        self.p.register_message_handler('fp', lambda *a: self.q.put(tuple(x.decode() for x in a)))
        for ev in ('file-loaded', 'video-reconfig'):  # 파일을 열 때마다 / 영상 크기가 정해졌을 때
            self.p.event_callback(ev)(lambda e, ev=ev: self.q.put((ev,)))
        # 열기 실패 (4 = 오류). 종료 사유는 콜백 안에서만 읽을 수 있음
        self.p.event_callback('end-file')(lambda e: e.data.reason == 4 and self.q.put(('load-failed',)))
        try:  # 한글 입력 상태여도 단축키가 먹도록 IME 끔
            ctypes.windll.imm32.ImmAssociateContextEx(int(root.wm_frame(), 16), None, 1)
        except Exception:
            pass
        # 임베드된 mpv 창은 입력이 꺼져 있어서(WS_DISABLED) 마우스·키·끌어다 놓기는 전부 tk 쪽에서 받는다
        self.video.bind('<Button-1>', self.click)
        self.video.bind('<Double-Button-1>', self.double_click)
        self.video.bind('<Button-3>', lambda e: self.popup(self.build_menu()))
        self.video.bind('<MouseWheel>', self.wheel)
        self.drop = hook_drop(root.winfo_id(), lambda files: files and self.q.put(('load', files[0])))
        # 버튼만 안 잘리면 되게: 좁은 영상에도 창을 맞출 수 있도록 시간·프레임 표시는 잘려도 됨 (DPI 반영)
        root.minsize(max(480, self.ctrl.winfo_reqwidth() - self.frame.winfo_reqwidth() - self.time.winfo_reqwidth()), 300)
        root.bind('<KeyPress>', self.on_key)  # 이 창 안에서만 (환경 설정 입력칸은 영향 없음)
        root.protocol('WM_DELETE_WINDOW', self.quit)
        root.focus_force()
        self.tick()

    # ---- 조작줄 ----
    def btn(self, parent, text, key, hint, side='left', font=ICON, cmd=None):
        b = tk.Label(parent, text=text, bg=BG, fg=FG, font=font, padx=5, cursor='hand2')
        b.pack(side=side, padx=1)
        b.bind('<Button-1>', lambda e: cmd() if cmd else self.key(key))
        b.bind('<Enter>', lambda e: (b.config(bg=HOVER), self.show_tip(e, hint)))
        b.bind('<Leave>', lambda e: (b.config(bg=BG), self.tip.withdraw()))
        return b

    def show_tip(self, e, text):
        self.tipl.config(text=text)
        self.tip.update_idletasks()
        w, h = self.tip.winfo_reqwidth(), self.tip.winfo_reqheight()
        right_half = e.x_root > self.root.winfo_rootx() + self.root.winfo_width() / 2
        self.tip.geometry(f'+{e.x_root - (w if right_half else 0)}+{e.y_root - h - 14}')
        self.tip.deiconify()

    def seek_to(self, e, flags):
        if self.p.duration:
            self.p.command('seek', min(max(e.x / max(e.widget.winfo_width(), 1), 0), 1) * self.p.duration, flags)

    # ---- 입력 ----
    def bind_keys(self):
        self.keys = set()
        for _, items in keymap(self.cfg):
            for k, cmd, _ in items:
                self.p.keybind(k, cmd)
                self.keys.add(k)

    def key(self, k):
        self.p.command('keypress', k)

    def on_key(self, e):
        k = tk_to_mpv(e.keycode, e.state)
        if k in self.keys:
            self.key(k)
            return 'break'  # Tab 포커스 이동, Alt 메뉴 이동 같은 tk 기본 동작 막음

    def click(self, e=None):
        self.before = (self.p.pause, self.p.time_pos)
        if self.p.idle_active:
            self.open()
        elif self.cfg['click'] == 'pause':
            self.p.cycle('pause')

    def double_click(self, e=None):
        if self.cfg['dblclick'] != 'fullscreen':
            return
        pause, pos = self.before  # 더블클릭의 첫 클릭이 재생을 바꿨으므로 원래 상태·프레임으로 되돌림
        self.p.pause = pause
        if pause and pos is not None:
            self.p.command('seek', pos, 'absolute+exact')
        self.set_fs(not self.fs)

    def wheel(self, e):
        up = e.delta > 0
        self.key({'volume': 'UP' if up else 'DOWN', 'seek': 'RIGHT' if up else 'LEFT',
                  'frame': 'f' if up else 'd'}[self.cfg['wheel']])

    def on_msg(self, cmd, *args):
        p = self.p
        {'load': lambda: self.load(args[0]), 'open': self.open, 'open-folder': self.open_folder,
         'open-url': self.open_url, 'paste': self.paste, 'load-failed': self.load_failed, 'open-sub': self.open_sub,
         'next': lambda: self.sibling(1), 'prev': lambda: self.sibling(-1),
         'goto': self.goto, 'speed-toggle': self.speed_toggle, 'ab-toggle': self.ab_toggle,
         'end-action': lambda: self.cycle('end_action', END_ACTION, '재생 완료 동작'),
         'ontop': lambda: self.cycle('ontop', ONTOP, '항상 위에'),
         'video-reset': self.video_reset, 'copy': self.copy_frame, 'shot': self.shot,
         'size': lambda: self.fit(float(args[0])), 'maximize': self.maximize,
         'fullscreen': lambda: self.set_fs(not self.fs), 'exit-fs': lambda: self.set_fs(False),
         'menu-sub': lambda: self.popup(self.track_menu(None, 'sub')),
         'menu-audio': lambda: self.popup(self.track_menu(None, 'audio')),
         'menu-recent': lambda: self.popup(self.recent_menu(None)),
         'settings': self.settings, 'help': self.help, 'call': lambda: args[0](), 'quit': self.quit,
         'file-loaded': self.file_loaded, 'video-reconfig': self.reconfig,
         'export': self.export_dialog, 'export-done': lambda: self.export_done(*args),
         }.get(cmd, lambda: p.show_text(f'알 수 없는 명령: {cmd}', 1500))()

    # ---- 열기 ----
    def load(self, path, play=False):
        # 새 파일에만 적용되는 옵션으로: 바꾸기 전 파일이 잠깐 재생돼 이어 보기 위치가 밀리는 일 없음.
        # 이어 보기를 물어볼 때는 일단 멈춘 채로 열고, 답을 들은 뒤 재생
        ask = self.cfg['resume'] == 'ask'
        self.loading, self.load_error, self.live, self.live_link = path, '', None, ''
        pause = 'no' if play or self.cfg['autoplay'] and not ask else 'yes'
        if is_url(path):  # 사이트 주소는 영상 주소를 알아내는 데 몇 초 걸림
            self.p.show_text('링크를 여는 중...', 30000)
        if CHZZK.match(path):
            def work():
                try:
                    r = chzzk(path)
                except Exception:
                    r = None
                self.q.put(('call', lambda: self.loading == path and self.open_chzzk(path, r, pause)))  # 그동안 다른 영상을 열었으면 그대로 둠
            threading.Thread(target=work, daemon=True).start()
            return
        if YOUTUBE.match(path):  # 라이브인지 함께 알아봄 (아니면 아무 일도 안 하고 아래에서 여는 대로 봄)
            threading.Thread(target=self.find_live, args=(path,), daemon=True).start()
        self.p.loadfile(path, pause=pause)

    def open_chzzk(self, path, found, pause):
        if not found:
            return self.p.loadfile(path, pause=pause)
        hls, title, live = found
        self.live_link = path if live else ''
        self.p.loadfile(hls, pause=pause, force_media_title=q(title))

    def find_live(self, link):  # 유튜브 라이브면 방송 시작부터 지금까지의 조각을 모두 찾아 통째로 엶 (다른 스레드에서, 몇 초)
        for retry in (lambda: None, lambda: time.sleep(3), self.update_ytdlp):  # 잠깐 끊긴 인터넷, 낡은 yt-dlp일 수 있음
            retry()
            if link != (self.loading or self.p.path):  # 그동안 다른 영상을 열었음
                return
            try:
                lv = YtLive(link)
            except Exception:
                continue
            if lv.src:
                self.q.put(('call', lambda: self.open_found(link, lv)))
            return
        self.q.put(('call', lambda: self.live_link == link and self.p.show_text(
            '라이브를 처음부터 불러오지 못했습니다. 실시간으로만 봅니다', 4000)))

    def open_found(self, link, lv):
        if link != (self.loading or self.p.path):
            return
        self.live, self.live_link, self.live_ask = lv, link if lv.status == 'is_live' else '', True
        self.loading = ''
        self.open_live(from_start=lv.status != 'is_live')  # 막 끝난 방송은 처음부터

    def open_live(self, from_start=False, play=False):
        lv = self.live  # 실시간은 끝에서 조각 3개쯤 앞부터 (더 가까우면 아직 안 온 조각을 기다리느라 끊김)
        self.p.loadfile(lv.url, start='0' if from_start else f'-{max(lv.dur * 3, 10)}',
                        pause='no' if play or self.cfg['autoplay'] else 'yes',
                        force_media_title=q(lv.title), resume_playback='no', demuxer_lavf_o=q(LIVE_OPT))

    def go_live(self):  # 실시간 버튼
        if not self.live_link:
            return self.p.show_text('라이브 방송을 볼 때 쓰는 버튼입니다', 2000)
        self.p.show_text('실시간으로 갱신하는 중...', 1500)
        self.p.speed = 1
        if self.live:
            self.open_live(play=True)
        else:
            self.load(self.live_link, play=True)

    def update_ytdlp(self):  # 사이트가 바뀌면 yt-dlp가 낡아서 못 여는 일이 잦음: 켜져 있는 동안 한 번만 최신으로 바꿈
        import subprocess
        if not self.ytdl_updated:
            self.ytdl_updated = True
            try:
                subprocess.run([YTDLP, '-U'], capture_output=True, timeout=120, creationflags=0x08000000)
            except Exception:
                pass

    def load_failed(self):
        url = self.loading
        direct = os.path.splitext(urllib.parse.urlparse(url).path)[1].lower() in VIDEO_EXT  # 영상 파일 주소는 yt-dlp와 무관
        if is_url(url) and not direct and not self.ytdl_updated and os.path.isfile(YTDLP):
            self.p.show_text('열지 못해서 yt-dlp를 최신으로 바꾸고 다시 시도합니다...', 120000)

            def update():
                self.update_ytdlp()
                self.q.put(('call', lambda: self.loading == url and self.load(url)))  # 그동안 다른 영상을 열었으면 그대로 둠
            threading.Thread(target=update, daemon=True).start()
            return
        self.load_error = '영상을 열지 못했습니다' + (' (링크와 인터넷 연결을 확인하세요)' if is_url(url) else '')
        if not self.p.path:
            self.p.command('show-text', self.load_error + '\n\n' + IDLE, 10 ** 9, 0)

    def name(self):  # 창 제목·팝업에 쓸 이름: 파일은 파일 이름, 링크는 영상 제목
        path = self.p.path or ''
        return urllib.parse.unquote(self.p.media_title or path) if is_url(path) else os.path.basename(path)

    def file_loaded(self):  # 파일을 열 때마다 (같은 파일을 다시 열어도)
        c = self.cfg
        self.loading = ''  # 여기부터 나는 오류는 재생 중 오류 (열기 실패가 아니라 yt-dlp 갱신·다시 열기 안 함)
        self.fit_pending = None if c['window_size'] == 'keep' else float(c['window_size'])
        # 이전 영상에 대한 팝업이 새 영상에 적용되지 않게 닫음 (내보내는 중이면 내보내기 창은 진행 표시로 남김)
        if self.resume_dlg is not None and self.resume_dlg.winfo_exists():
            self.resume_dlg.destroy()
        if not self.export and self.export_dlg is not None and self.export_dlg.winfo_exists():
            self.export_dlg.destroy()
        if self.live and self.p.path == self.live.url:
            if self.live_ask:
                self.live_ask = False
                self.ask_live()
            else:  # 실시간 버튼으로 다시 엶: 그동안 바꾼 창 크기를 그대로 둠
                self.fit_pending = None
            return
        info = ytdl_info(self.p) if is_url(self.p.path) else None
        if info and info.get('is_live'):
            self.live_link = self.p.path
        if self.live_link:  # 라이브는 이어 보기를 묻지 않음 (위치가 의미 없음)
            if c['autoplay']:
                self.p.pause = False
            return
        if c['resume'] != 'ask':
            return
        start = self.p['start']  # 저장된 위치에서 열리면 mpv가 이 파일에만 시작 위치를 넣어 둠 (없으면 'none')
        try:
            pos = float(start)
        except (TypeError, ValueError):
            pos = None
        if pos and pos > 1:
            self.ask_resume(pos)
        elif c['autoplay']:
            self.p.pause = False

    def ask_resume(self, pos):
        def answer(resume):
            if not resume:
                self.p.command('seek', 0, 'absolute+exact')
            if self.cfg['autoplay']:
                self.p.pause = False
        self.ask('이어 보기', f'{self.name()}\n\n이전에 보던 위치가 있습니다: {fmt(pos)}\n어디서부터 재생할까요?',
                 '이어서 보기', '처음부터', '환경 설정(F5) › 재생에서 항상 이어서 보기로 바꿀 수 있습니다', answer)

    def ask_live(self):
        lv = self.live
        span = hm((lv.last - lv.first + 1) * lv.dur)
        what = f'방송 시작부터 지금까지 {span}' if lv.first == 0 else f'최근 {span}'  # 아주 긴 방송은 앞부분이 지워져 있음
        if lv.status != 'is_live':
            return self.p.show_text(f'끝난 라이브: 방송 전체 {span} 분량을 불러왔습니다', 4000)

        def answer(from_start):
            if from_start:
                self.p.command('seek', 0, 'absolute+exact')
            if self.cfg['autoplay']:
                self.p.pause = False
        self.ask('라이브 방송', f'{lv.title}\n\n{what} 분량을 모두 불러왔습니다.\n어디서부터 볼까요?', '처음부터', '실시간',
                 '탐색바로 어느 시점이든 오갈 수 있습니다 · 실시간 버튼: 방송 중인 장면으로', answer, close=False)

    def check_update(self, manual=False):
        def work():
            try:
                r = json.load(http_get(f'https://api.github.com/repos/{REPO}/releases/latest'))
                self.q.put(('call', lambda: self.update_result(r['tag_name'], r['html_url'], manual)))
            except Exception:
                if manual:
                    self.q.put(('call', lambda: self.p.show_text('새 버전을 확인하지 못했습니다 (인터넷 연결을 확인하세요)', 3000)))
        threading.Thread(target=work, daemon=True).start()

    def update_result(self, tag, url, manual):
        if not newer(tag):
            if manual:
                self.p.show_text(f'최신 버전입니다 ({VERSION})', 2500)
            return
        if not manual and self.resume_dlg is not None and self.resume_dlg.winfo_exists():
            return  # 다른 팝업에 답하는 중이면 다음 실행 때 알림
        import webbrowser
        self.ask('새 버전', f'새 버전 {tag.lstrip("v")}이 나왔습니다 (지금 쓰는 버전 {VERSION}).\n내려받기 페이지를 열까요?',
                 '내려받기 페이지 열기', '나중에', '새 폴더에 압축을 풀고 지금 폴더의 data 폴더를 옮기면 설정이 이어집니다',
                 lambda yes: yes and webbrowser.open(url), close=False)

    def ask(self, title, text, yes, no, hint, on_answer, close=True):
        """둘 중 하나를 고르는 팝업 (Enter = yes, Esc = no, 창 닫기 = close). 답하기 전에는 다른 조작이 안 됨"""
        if self.resume_dlg is not None and self.resume_dlg.winfo_exists():
            self.resume_dlg.destroy()
        d = self.resume_dlg = tk.Toplevel(self.root)
        d.title(title)
        d.transient(self.root)
        d.resizable(False, False)
        ttk.Label(d, text=text, justify='center', padding=(28, 18, 28, 8)).pack()
        bar = ttk.Frame(d, padding=(16, 6, 16, 16))
        bar.pack()

        def choose(answer):
            if not d.winfo_exists():
                return
            on_answer(answer)
            d.destroy()
            self.root.focus_force()
        self.resume_choose = choose
        b = ttk.Button(bar, text=f'{yes} (Enter)', command=lambda: choose(True))
        b.pack(side='left', padx=6)
        ttk.Button(bar, text=f'{no} (Esc)', command=lambda: choose(False)).pack(side='left', padx=6)
        ttk.Label(d, text=hint, foreground='#777', padding=(16, 0, 16, 12)).pack()
        d.bind('<Return>', lambda e: choose(True))
        d.bind('<Escape>', lambda e: choose(False))
        d.protocol('WM_DELETE_WINDOW', lambda: choose(close))
        d.update_idletasks()
        r = self.root
        d.geometry(f'+{r.winfo_rootx() + (r.winfo_width() - d.winfo_width()) // 2}'
                   f'+{r.winfo_rooty() + (r.winfo_height() - d.winfo_height()) // 3}')
        d.focus_force()
        b.focus_set()
        d.grab_set()  # 답하기 전에는 다른 조작이 안 되게 (끌어다 놓기로 새 영상을 열면 이 창은 닫힘)

    def reconfig(self):  # 영상 크기가 정해진 뒤에 창을 맞춤 (파일을 연 직후에는 크기를 아직 모름)
        if self.fit_pending:
            self.fit(self.fit_pending)
            self.fit_pending = None

    def open(self):
        cur = self.p.path
        f = filedialog.askopenfilename(
            parent=self.root, title='동영상 열기', initialdir=os.path.dirname(cur) if cur and not is_url(cur) else None,
            filetypes=[('동영상', ' '.join('*' + x for x in VIDEO_EXT)), ('모든 파일', '*.*')])
        if f:
            self.load(f)

    def open_folder(self):
        d = filedialog.askdirectory(parent=self.root, title='폴더 열기')
        files = sorted((f for f in os.listdir(d) if f.lower().endswith(VIDEO_EXT)), key=natkey) if d else []
        if files:
            self.load(os.path.join(d, files[0]))
        elif d:
            self.p.show_text('이 폴더에는 동영상이 없습니다', 2000)

    def clip_url(self):  # 클립보드에 복사해 둔 링크 (없으면 '')
        try:
            s = self.root.clipboard_get().strip()
        except tk.TclError:
            return ''
        return s if is_url(s) and not any(c.isspace() for c in s) else ''

    def open_url(self):
        url = simpledialog.askstring('링크 열기', '동영상 주소 (유튜브 등 사이트 주소 또는 영상 파일 주소)',
                                     initialvalue=self.clip_url(), parent=self.root)
        if url and url.strip():
            self.load(url.strip())

    def paste(self):
        url = self.clip_url()
        if url:
            self.load(url)
        else:
            self.p.show_text('복사해 둔 동영상 링크가 없습니다 (링크를 복사한 뒤 Ctrl+V)', 2500)

    def open_sub(self):
        f = filedialog.askopenfilename(parent=self.root, title='자막 열기', filetypes=[('자막', SUB_EXT), ('모든 파일', '*.*')])
        if f:
            self.p.command('sub-add', f)

    def sibling(self, step):
        cur = self.p.path
        if not cur or not os.path.isfile(cur):
            return
        d, name = os.path.split(os.path.abspath(cur))
        files = sorted({f for f in os.listdir(d) if f.lower().endswith(VIDEO_EXT) and os.path.isfile(os.path.join(d, f))}
                       | {name}, key=natkey)
        i = files.index(name) + step
        if 0 <= i < len(files):
            self.load(os.path.join(d, files[i]))
        else:
            self.p.show_text('마지막 파일입니다' if step > 0 else '첫 파일입니다', 1500)

    # ---- 재생 ----
    def goto(self):
        s = simpledialog.askstring('위치로 이동', '시간 (예: 1:23.456) 또는 프레임 번호 (예: #1234)', parent=self.root)
        if s:
            self.seek_text(s)

    def seek_text(self, s):
        s = s.strip()
        try:
            if s.startswith('#'):
                # mpv 정확 탐색은 '목표 시각 이후 첫 프레임'을 보여 주므로 프레임 n 반 칸 앞을 목표로
                self.p.command('seek', max(int(s[1:]) - 0.5, 0) / self.p.container_fps, 'absolute+exact')
            else:
                self.p.command('seek', s, 'absolute+exact')
        except Exception:
            self.p.show_text(f'형식이 맞지 않습니다: {s}', 2000)

    def speed_toggle(self):
        if abs(self.p.speed - 1) > 1e-9:
            self.prev_speed, self.p.speed = self.p.speed, 1.0
        elif self.prev_speed:
            self.p.speed = self.prev_speed
        self.p.show_text(f'재생 속도 {self.p.speed:g}배', 1200)

    def ab_toggle(self):
        a, b = self.p.ab_loop_a, self.p.ab_loop_b
        if isinstance(a, float) or isinstance(b, float):
            self.ab_saved = (a, b)
            self.p['ab-loop-a'] = self.p['ab-loop-b'] = 'no'
            self.p.show_text('구간 반복 해제', 1200)
        elif self.ab_saved:
            self.p['ab-loop-a'], self.p['ab-loop-b'] = self.ab_saved
            self.p.show_text('구간 반복 사용', 1200)

    def video_reset(self):
        for k in ('brightness', 'contrast', 'saturation', 'hue'):
            self.cfg[k] = 0  # W/E 등으로 mpv 값만 바뀌어 있을 수 있어 비교 없이 적용
            self.apply(k)
        self.p.show_text('영상 속성 초기화', 1200)

    def shot(self):
        try:
            r = self.p.command('screenshot', 'subtitles' if self.cfg['shot_subs'] else 'video')
            self.p.show_text(f'캡처 저장: {os.path.basename(r["filename"])}', 2000)
        except Exception as ex:
            self.p.show_text(f'캡처 실패: {ex}', 2500)

    def ab_button(self):  # A-B 버튼: 누를 때마다 시작 → 끝 → 해제
        if not isinstance(self.p.ab_loop_a, float):
            self.key('[')
        elif not isinstance(self.p.ab_loop_b, float):
            self.key(']')
        else:
            self.p['ab-loop-a'] = self.p['ab-loop-b'] = 'no'
            self.p.show_text('구간 반복 해제', 1200)

    def copy_frame(self):
        try:
            set_clipboard_dib(frame_dib(self.p.command('screenshot-raw', 'subtitles' if self.cfg['shot_subs'] else 'video')))
            self.p.show_text('현재 화면을 클립보드에 복사했습니다', 1500)
        except Exception as ex:
            self.p.show_text(f'복사 실패: {ex}', 2500)

    # ---- 창 ----
    def toggle_ontop(self):
        self.set('ontop', 'never' if self.cfg['ontop'] != 'never' else 'always')
        self.p.show_text('항상 위에: ' + ONTOP[self.cfg['ontop']], 1200)

    def cycle(self, key, options, label):
        keys = list(options)
        self.set(key, keys[(keys.index(self.cfg[key]) + 1) % len(keys)])
        self.p.show_text(f'{label}: {options[self.cfg[key]]}', 1500)

    def fit(self, scale):
        vp = self.p.video_params or {}
        w, h = vp.get('dw'), vp.get('dh')
        if (vp.get('rotate', 0) + (self.p.video_rotate or 0)) % 180 == 90:
            w, h = h, w
        if not w or not h or self.fs:
            return
        if self.root.state() == 'zoomed':
            self.root.state('normal')
        bar = self.ctrl.winfo_height()
        k = min(scale, self.root.winfo_screenwidth() * 0.9 / w, (self.root.winfo_screenheight() * 0.85 - bar) / h)
        self.root.geometry(f'{int(w * k)}x{int(h * k) + bar}')

    def maximize(self):
        self.root.state('normal' if self.root.state() == 'zoomed' else 'zoomed')

    def set_fs(self, on):
        self.fs, self.still, self.last_pt = on, 0, None
        self.root.attributes('-fullscreen', on)
        self.video.config(cursor='')
        if on:
            self.ctrl.pack_forget()
        else:
            self.ctrl.place_forget()
            self.ctrl.pack(side='bottom', fill='x', before=self.video)

    # ---- 메뉴 (오른쪽 클릭, L, A, Ctrl+Y) ----
    def popup(self, m):
        if self.menu is not None:
            self.menu.destroy()  # 지난 메뉴 정리
        self.menu = m
        m.tk_popup(self.root.winfo_pointerx(), self.root.winfo_pointery())

    def radio(self, menu, items, current, pick):
        v = tk.StringVar(menu, value=str(current))
        self.menu_vars.append(v)  # 변수가 사라지면 메뉴의 선택 표시도 사라지므로 메뉴가 떠 있는 동안 살려 둠
        for value, label in items:
            menu.add_radiobutton(label=label, variable=v, value=str(value), command=lambda x=value: pick(x))

    def track_menu(self, parent, kind):
        if parent is None:
            self.menu_vars = []
        m = tk.Menu(parent or self.root, tearoff=0)
        tracks = [t for t in self.p.track_list or [] if t['type'] == kind]
        items = [('no', '사용 안 함')] + [
            (t['id'], f"{t['id']}. {t.get('title') or t.get('lang') or t.get('codec') or ''}"
                      + (f" [{t['lang']}]" if t.get('title') and t.get('lang') else '')
                      + (' (외부 파일)' if t.get('external') else '')) for t in tracks]
        cur = next((t['id'] for t in tracks if t.get('selected')), 'no')
        prop = 'sid' if kind == 'sub' else 'aid'
        self.radio(m, items, cur, lambda x: self.p.__setitem__(prop, x))
        return m

    def recent_menu(self, parent):
        m = tk.Menu(parent or self.root, tearoff=0)
        for i, f in enumerate(self.cfg['recent']):
            m.add_command(label=f'{i + 1}. {os.path.basename(f) or f}', command=lambda f=f: self.load(f))
        if not self.cfg['recent']:
            m.add_command(label='(없음)', state='disabled')
        return m

    def build_menu(self):
        p, m, k = self.p, tk.Menu(self.root, tearoff=0), self.key
        self.menu_vars = []

        def sub(parent, label):
            s = tk.Menu(parent, tearoff=0)
            parent.add_cascade(label=label, menu=s)
            return s
        m.add_command(label='파일 열기...', accelerator='Ctrl+O', command=self.open)
        m.add_command(label='폴더 열기...', accelerator='F2', command=self.open_folder)
        m.add_command(label='링크 열기...', accelerator='Ctrl+U', command=self.open_url)
        m.add_command(label='복사한 링크 열기', accelerator='Ctrl+V', command=self.paste)
        m.add_cascade(label='최근 파일', menu=self.recent_menu(m))
        m.add_command(label='닫기', accelerator='F4', command=lambda: k('F4'))
        m.add_separator()
        play = sub(m, '재생')
        for label, acc, key in (('재생 / 일시 정지', 'Space', 'SPACE'), ('이전 프레임', 'D', 'd'), ('다음 프레임', 'F', 'f'),
                                ('처음으로', 'Backspace', 'BS'), ('이전 파일', 'PgUp', 'PGUP'), ('다음 파일', 'PgDn', 'PGDWN')):
            play.add_command(label=label, accelerator=acc, command=lambda x=key: k(x))
        play.add_command(label='이동할 위치 직접 입력...', accelerator='G', command=self.goto)
        play.add_separator()
        self.radio(sub(play, '재생 속도'), [(s, f'{s}배') for s in (0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 2.0)],
                   round(p.speed, 2), lambda x: setattr(p, 'speed', x))
        ab = sub(play, '구간 반복')
        ab.add_command(label='시작 위치 설정', accelerator='[', command=lambda: k('['))
        ab.add_command(label='끝 위치 설정', accelerator=']', command=lambda: k(']'))
        ab.add_command(label='구간 반복 사용 / 해제', accelerator='\\', command=self.ab_toggle)
        ab.add_command(label='구간 내보내기...', accelerator='Alt+C', command=self.export_dialog)
        self.radio(sub(play, '재생 완료 동작'), END_ACTION.items(), self.cfg['end_action'], lambda x: self.set('end_action', x))
        subs = sub(m, '자막')
        subs.add_cascade(label='자막 선택', menu=self.track_menu(subs, 'sub'))
        subs.add_command(label='자막 열기...', accelerator='Alt+O', command=self.open_sub)
        subs.add_command(label='자막 보이기 / 숨기기', accelerator='Alt+H', command=lambda: k('Alt+h'))
        subs.add_command(label='자막 싱크 초기화', accelerator='/', command=lambda: k('/'))
        snd = sub(m, '소리')
        snd.add_cascade(label='소리 선택', menu=self.track_menu(snd, 'audio'))
        snd.add_command(label='음소거', accelerator='M', command=lambda: k('m'))
        snd.add_command(label='소리 싱크 초기화', accelerator='Shift+/', command=lambda: k('?'))
        vid = sub(m, '영상')
        ratios = (('16:9', 16 / 9), ('4:3', 4 / 3), ('2.35:1', 2.35), ('1.85:1', 1.85))
        asp = p['video-aspect-override']
        cur = next((s for s, x in ratios if isinstance(asp, float) and abs(asp - x) < 0.01), '-1')
        self.radio(sub(vid, '화면 비율'), [('-1', '원본 비율')] + [(s, s) for s, _ in ratios], cur,
                   lambda x: p.command('set', 'video-aspect-override', x))
        self.radio(sub(vid, '회전'), [(r, f'{r}°') for r in (0, 90, 180, 270)], p['video-rotate'],
                   lambda x: setattr(p, 'video_rotate', x))
        vid.add_command(label='좌우 반전', accelerator='Ctrl+Z', command=lambda: k('Ctrl+z'))
        vid.add_command(label='상하 반전', accelerator='Ctrl+P', command=lambda: k('Ctrl+p'))
        vid.add_command(label='영상 속성 초기화', accelerator='Q', command=self.video_reset)
        vid.add_command(label='화면 위에 재생 정보 보기', accelerator='Tab', command=lambda: k('TAB'))
        win = sub(m, '창')
        self.radio(sub(win, '항상 위에'), ONTOP.items(), self.cfg['ontop'], lambda x: self.set('ontop', x))
        for i, s in enumerate((0.5, 1, 1.5, 2)):
            win.add_command(label=f'영상의 {s}배 크기', accelerator=str(i + 1), command=lambda s=s: self.fit(s))
        win.add_command(label='최대화 / 복원', accelerator='6', command=self.maximize)
        win.add_command(label='전체 화면', accelerator='Enter', command=lambda: self.set_fs(not self.fs))
        m.add_separator()
        m.add_command(label='현재 화면 바로 캡처', accelerator='Ctrl+E', command=lambda: k('Ctrl+e'))
        m.add_command(label='현재 화면 복사', accelerator='Ctrl+C', command=self.copy_frame)
        m.add_command(label='구간 내보내기 (자르기)...', accelerator='Alt+C', command=self.export_dialog)
        m.add_command(label='캡처 폴더 열기', command=self.open_shot_dir)
        m.add_separator()
        m.add_command(label='환경 설정...', accelerator='F5', command=self.settings)
        m.add_command(label='단축키 목록', accelerator='F1', command=self.help)
        m.add_command(label=f'새 버전 확인... (지금 {VERSION})', command=lambda: self.check_update(True))
        return m

    # ---- 환경 설정 ----
    def set(self, key, value):
        if self.cfg.get(key) != value:
            self.cfg[key] = value
            self.apply(key)

    def apply(self, key):
        try:
            if key in MPV_OPT:
                prop, conv = MPV_OPT[key]
                self.p[prop] = conv(self.cfg[key])
            if key in ('seek1', 'seek2', 'seek3', 'seek4', 'speed_step', 'shot_subs'):
                self.bind_keys()
        except Exception as ex:
            self.p.show_text(f'설정을 적용하지 못했습니다: {key} ({ex})', 3000)

    def save(self):
        p, c = self.p, self.cfg
        try:
            for k in READ_BACK:
                c[k] = p[MPV_OPT[k][0]]
            c['volume'] = float(p.volume)
            if not self.fs and self.root.state() == 'normal':
                c['geometry'] = self.root.geometry()
            os.makedirs(os.path.dirname(self.cfg_file), exist_ok=True)
            tmp = f'{self.cfg_file}.{os.getpid()}.tmp'  # 플레이어를 둘 띄워도 임시 파일이 겹치지 않게
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump(c, f, ensure_ascii=False, indent=1)
            os.replace(tmp, self.cfg_file)  # 쓰다 꺼져도 설정 파일이 깨지지 않게
        except Exception as ex:
            print('설정 저장 실패:', ex)

    def open_shot_dir(self):
        os.makedirs(self.cfg['shot_dir'], exist_ok=True)
        os.startfile(self.cfg['shot_dir'])

    def settings(self, tab=0):
        if self.dlg is not None and self.dlg.winfo_exists():  # 다시 누르면 단축키로 바뀐 값까지 반영해 새로 그림
            tab = self.nb.index('current')
            self.dlg.destroy()
        for k in READ_BACK:  # 단축키로 바뀐 명도·자막 위치 등을 설정 창에 맞게
            self.cfg[k] = self.p[MPV_OPT[k][0]]
        d = self.dlg = tk.Toplevel(self.root)
        d.title('환경 설정')
        d.transient(self.root)  # 항상 위에일 때도 설정 창이 뒤로 숨지 않게
        d.resizable(False, False)
        self.nb = nb = ttk.Notebook(d)
        nb.pack(fill='both', expand=True, padx=10, pady=(10, 0))
        tabs = {}
        for name, key, label, kind, _, extra in SETTINGS:
            if name not in tabs:
                tabs[name] = ttk.Frame(nb, padding=14)
                tabs[name].columnconfigure(1, weight=1)
                nb.add(tabs[name], text=f'  {name}  ')
            self.setting_row(tabs[name], key, label, kind, extra)
        ttk.Label(tabs['캡처'], text='Ctrl+E: 바로 저장 · Ctrl+C: 클립보드로 복사', foreground='#666').grid(
            row=99, column=0, columnspan=3, sticky='w', pady=(10, 0))
        f = ttk.Frame(nb, padding=14)  # 팟플레이어 환경 설정의 '연결'
        nb.add(f, text='  연결  ')
        ttk.Label(f, wraplength=470, justify='left', text=(
            '동영상 파일(.mp4 .mkv .avi 등 19종)을 더블클릭하면 프레임 플레이어로 열리게 합니다.\n\n'
            'Windows는 보안상 프로그램이 스스로 기본 앱을 바꾸지 못하게 막아 두어서, 버튼을 누르면 등록한 뒤 '
            'Windows 기본 앱 설정 화면을 열어 드립니다. 거기서 마지막으로 직접 골라 주세요.')).pack(anchor='w')
        self.assoc_status = ttk.Label(f, foreground='#666', wraplength=470, justify='left')
        self.assoc_status.pack(anchor='w', pady=(10, 0))
        ttk.Button(f, text='기본 앱으로 설정...', command=self.set_default_app).pack(anchor='w', pady=(12, 0))
        ttk.Button(f, text='등록 해제', command=self.remove_default_app).pack(anchor='w', pady=(6, 0))
        self.update_assoc_status()
        bar = ttk.Frame(d, padding=10)
        bar.pack(fill='x')
        ttk.Button(bar, text='기본값으로', command=self.reset_settings).pack(side='left')
        ttk.Button(bar, text='단축키 목록', command=self.help).pack(side='left', padx=6)
        ttk.Button(bar, text='닫기', command=self.close_settings).pack(side='right')
        d.protocol('WM_DELETE_WINDOW', self.close_settings)
        d.bind('<Escape>', lambda e: self.close_settings())
        nb.select(tab)

    def setting_row(self, f, key, label, kind, extra):
        r, val = f.grid_size()[1], self.cfg[key]
        if kind == 'bool':
            v = tk.BooleanVar(f, value=val)
            ttk.Checkbutton(f, text=label, variable=v, command=lambda: self.set(key, v.get())).grid(
                row=r, column=0, columnspan=3, sticky='w', pady=4)
            return
        ttk.Label(f, text=label).grid(row=r, column=0, sticky='w', pady=4, padx=(0, 14))
        if kind in ('choice', 'device'):
            opts = extra if kind == 'choice' else {x['name']: '자동 선택' if x['name'] == 'auto' else x['description']
                                                   for x in self.p.audio_device_list}
            cb = ttk.Combobox(f, state='readonly', values=list(opts.values()), width=34)
            cb.set(opts.get(val, val))
            cb.bind('<<ComboboxSelected>>', lambda e: self.set(key, list(opts)[cb.current()]))
            cb.grid(row=r, column=1, sticky='we')
        elif kind == 'num':
            v = tk.StringVar(f, value=str(val))

            def num_changed(*_):
                s = v.get().strip()
                if s.isdigit() and extra[0] <= int(s) <= extra[1]:
                    self.set(key, int(s))
            v.trace_add('write', num_changed)
            sp = ttk.Spinbox(f, from_=extra[0], to=extra[1], textvariable=v, width=8)
            sp.grid(row=r, column=1, sticky='w')
            sp.bind('<FocusOut>', lambda e: v.set(str(self.cfg[key])))  # 범위 밖 값을 쳤으면 실제 적용값으로 되돌려 보여 줌
        elif kind == 'slider':
            s = tk.Scale(f, from_=extra[0], to=extra[1], orient='horizontal', length=280, highlightthickness=0)
            s.set(val)
            s.config(command=lambda x: self.set(key, int(float(x))))
            s.grid(row=r, column=1, sticky='w')
        else:  # text, dir: 다 입력하고 나서 적용 (글꼴 이름을 치는 중에 매번 바뀌지 않게)
            v = tk.StringVar(f, value=val)
            e = ttk.Entry(f, textvariable=v, width=36)
            e.grid(row=r, column=1, sticky='we')
            for ev in ('<FocusOut>', '<Return>'):
                e.bind(ev, lambda _: self.set(key, v.get().strip()))
            if kind == 'dir':
                def browse():
                    picked = filedialog.askdirectory(parent=self.dlg, initialdir=v.get())
                    if picked:
                        v.set(os.path.normpath(picked))
                        self.set(key, v.get())
                ttk.Button(f, text='찾아보기', command=browse).grid(row=r, column=2, padx=(6, 0))
                ttk.Button(f, text='열기', command=self.open_shot_dir).grid(row=r, column=3, padx=(6, 0))

    def update_assoc_status(self):
        cmd = reg_get(fr'{CLASSES}\{PROG_ID}\shell\open\command')
        text = '현재 상태: 등록 안 됨' if not cmd else f'현재 상태: 등록됨 → {cmd}'
        if self.dlg is not None and self.dlg.winfo_exists():
            self.assoc_status.config(text=text)

    def set_default_app(self):
        if not getattr(sys, 'frozen', False):
            return messagebox.showinfo('기본 앱 설정', 'exe(FramePlayer.exe)로 실행했을 때만 등록할 수 있습니다.', parent=self.dlg)
        try:
            register_assoc(sys.executable)
        except OSError as ex:
            return messagebox.showerror('기본 앱 설정', f'등록하지 못했습니다: {ex}', parent=self.dlg)
        self.update_assoc_status()
        try:  # 이 앱의 기본 앱 설정 페이지 (Windows 11), 안 되면 기본 앱 설정 첫 화면
            os.startfile(f'ms-settings:defaultapps?registeredAppUser={REG_APP}')
        except OSError:
            os.startfile('ms-settings:defaultapps')
        messagebox.showinfo('기본 앱 설정', (
            '등록했습니다. 방금 열린 Windows 설정 화면에서 골라 주세요.\n\n'
            '• 맨 위에 [기본값 설정] 버튼이 있으면 누르면 끝입니다.\n'
            '• 없으면 .mp4, .mkv 같은 확장자를 하나씩 눌러 \'프레임 플레이어\'를 고르세요.\n\n'
            '다른 방법: 동영상 파일을 오른쪽 클릭 → 연결 프로그램 → 다른 앱 선택 → 프레임 플레이어 → [항상]\n\n'
            '플레이어 폴더를 옮겨도, 옮긴 곳에서 한 번 실행하면 등록된 경로가 자동으로 바뀝니다.'), parent=self.dlg)

    def remove_default_app(self):
        try:
            unregister_assoc(os.path.basename(sys.executable) if getattr(sys, 'frozen', False) else 'FramePlayer.exe')
        except OSError as ex:
            return messagebox.showerror('등록 해제', f'해제하지 못했습니다: {ex}', parent=self.dlg)
        self.update_assoc_status()
        messagebox.showinfo('등록 해제', '프레임 플레이어 연결 등록을 지웠습니다.\n'
                            '이미 기본 앱으로 골라 둔 확장자는 Windows 설정에서 다른 앱으로 바꿔 주세요.', parent=self.dlg)

    def close_settings(self):
        self.root.focus_set()  # 입력칸에서 FocusOut이 먼저 나서 마지막 입력도 적용됨
        self.dlg.update()
        self.save()
        self.dlg.destroy()

    def reset_settings(self):
        for k, v in DEFAULTS.items():
            self.cfg[k] = v  # 단축키로 mpv 값만 바뀐 항목도 있어 비교 없이 적용
            self.apply(k)
        self.bind_keys()
        self.settings()

    def help(self):
        if self.helpw is not None and self.helpw.winfo_exists():
            self.helpw.deiconify()
            self.helpw.lift()
            return
        w = self.helpw = tk.Toplevel(self.root)
        w.title(f'단축키 목록 · 프레임 플레이어 {VERSION}')
        w.transient(self.root)
        t = tk.Text(w, width=74, height=34, font=UI, wrap='none', padx=14, pady=10, tabs=(175,), relief='flat')
        sb = ttk.Scrollbar(w, command=t.yview)
        t.config(yscrollcommand=sb.set)
        sb.pack(side='right', fill='y')
        t.pack(fill='both', expand=True)
        t.tag_config('h', font=(UI[0], 11, 'bold'), spacing1=10, spacing3=2)
        groups = keymap(self.cfg) + [('마우스', [(0, 0, ('왼쪽 클릭 / 두 번 클릭', '재생·일시 정지 / 전체 화면')),
                                               (0, 0, ('오른쪽 클릭', '메뉴')), (0, 0, ('휠', '소리 (환경 설정에서 바꿀 수 있음)')),
                                               (0, 0, ('탐색바 위에서 휠', '1프레임씩 이동')),
                                               (0, 0, ('끌어다 놓기', '파일 열기'))])]
        for group, items in groups:
            t.insert('end', group + '\n', 'h')
            for _, _, h in items:
                if h:
                    t.insert('end', f'{h[0]}\t{h[1]}\n')
        t.config(state='disabled')
        w.bind('<Escape>', lambda e: w.destroy())

    # ---- 화면 갱신 ----
    def draw_seek(self, pos, dur, a, b):
        c, w = self.seek, self.seek.winfo_width()
        c.delete('all')
        c.create_rectangle(0, 7, w, 11, fill='#3a3a3a', width=0)
        if not dur:
            return

        def x(t):
            return w * min(max(t / dur, 0), 1)
        if isinstance(a, float):
            c.create_rectangle(x(a), 3, x(b) if isinstance(b, float) else x(a) + 3, 15, fill='#7a6420', width=0)
        c.create_rectangle(0, 7, x(pos), 11, fill=ACCENT, width=0)
        c.create_oval(x(pos) - 6, 3, x(pos) + 6, 15, fill='white', width=0)

    def tick(self):
        try:
            while not self.closed and not self.q.empty():
                self.on_msg(*self.q.get())
            if not self.closed:
                self.refresh()
        finally:  # 한 번 오류가 나도 화면 갱신은 계속
            if not self.closed:
                self.root.after(50, self.tick)

    def refresh(self):
        p, c = self.p, self.cfg
        path, pos, dur = p.path, p.time_pos or 0, p.duration or 0
        if path != self.path:
            self.path, self.ab_saved = path, None  # \ 키가 이전 영상의 반복 구간을 되살리지 않게
            if path:
                p.command('show-text', '', 1)
                if os.path.isfile(path):  # 주소(URL)는 로그인 토큰이 들어 있을 수 있어 기록하지 않음
                    c['recent'] = [path] + [r for r in c['recent'] if r != path][:9]
            else:
                p.command('show-text', (self.load_error + '\n\n' if self.load_error else '') + IDLE, 10 ** 9, 0)  # OSD를 꺼도 안내는 보이게
        title = f'{self.name()} - 프레임 플레이어' if path else '프레임 플레이어'  # 링크는 영상 제목을 늦게 알게 됨
        if title != self.shown_title:
            self.shown_title = title
            self.root.title(title)
        if self.export:
            self.export_progress()
        self.wait_ticks = self.wait_ticks + 1 if is_url(path) and (p.seeking or p.paused_for_cache) else 0
        if self.wait_ticks and self.wait_ticks % 40 == 0:  # 2초마다: 멈춘 것처럼 보이지 않게
            p.show_text('인터넷에서 불러오는 중...', 2500)
        playing = bool(path) and not p.pause
        if p.eof_reached and self.play_ticks >= 3:  # 재생하다 끝에 닿았을 때만 (프레임 이동으로 끝에 간 건 제외)
            action = c['end_action']
            if action == 'next':
                self.sibling(1)
            elif action == 'close':
                p.command('stop')
            elif action == 'quit':
                return self.quit()
        self.play_ticks = self.play_ticks + 1 if playing else 0
        mode = c['ontop']
        top = mode == 'always' or (mode == 'playing' and playing) or (mode == 'fullscreen' and self.fs)
        if top != self.topmost:
            self.topmost = top
            self.root.attributes('-topmost', top)
        self.pin.config(fg=ACCENT if mode != 'never' else FG)
        behind = self.live and dur - pos > max(self.live.dur * 6, 30)
        self.live_btn.config(fg=DIM if not self.live_link else FG if behind else ACCENT)
        self.play.config(text='⏸' if playing else '▶')
        self.time.config(text=f'{fmt(pos)} / {fmt(dur)}')
        n, total, fps = p.estimated_frame_number, p.estimated_frame_count, p.container_fps
        self.frame.config(text=f'프레임 {n} / {total} · {fps:.5g}fps' if path and n is not None and fps else '')
        self.speed.config(text=f'{p.speed:.2f}x')
        self.mute.config(text='🔇' if p.mute else '🔊')
        v, vw = self.vol, self.vol.winfo_width()
        v.delete('all')
        v.create_rectangle(0, 7, vw, 11, fill='#3a3a3a', width=0)
        vmax = float(c['volume_max'])
        v.create_rectangle(0, 7, vw * min(p.volume / vmax, 1), 11, fill=DIM if p.mute else FG, width=0)
        if vmax > 100:  # 100% 위치 눈금
            v.create_line(vw * 100 / vmax, 4, vw * 100 / vmax, 14, fill=DIM)
        a, b = p.ab_loop_a, p.ab_loop_b
        self.ab.config(fg=ACCENT if isinstance(a, float) else FG)
        self.draw_seek(pos, dur, a, b)
        if self.fs:  # 전체 화면: 마우스가 아래쪽에 오면 조작줄 표시, 1.5초 가만히 있으면 커서 숨김
            r = self.root
            pt = r.winfo_pointerxy()
            self.still = self.still + 1 if pt == self.last_pt else 0
            self.last_pt = pt
            cursor = 'none' if self.still > 30 else ''
            if self.video['cursor'] != cursor:
                self.video.config(cursor=cursor)
            near = pt[1] > r.winfo_rooty() + r.winfo_height() - 110
            if near and not self.ctrl.winfo_ismapped():
                self.ctrl.place(relx=0, rely=1, relwidth=1, anchor='sw')
                self.ctrl.lift()
            elif not near and self.ctrl.winfo_ismapped():
                self.ctrl.place_forget()

    # ---- 구간 내보내기 ----
    def export_dialog(self):
        p = self.p
        if not p.path or not p.duration:
            p.show_text('먼저 영상을 여세요', 1500)
            return
        if self.live_link and not (self.live and p.path == self.live.url):
            # 내보내기 엔진이 라이브에 따로 접속하면 시각의 기준이 달라 엉뚱한 장면을 자름
            p.show_text('이 라이브는 방송 중에 자를 수 없습니다. 방송이 끝난 뒤 다시보기 링크로 잘라 주세요', 4000)
            return
        if self.export_dlg is not None and self.export_dlg.winfo_exists():
            self.export_dlg.deiconify()
            self.export_dlg.lift()
            return
        # 창을 연 때의 영상으로 고정 (다른 영상이 열리면 이 창은 닫힘)
        src, src_dur, src_fps, src_name = p.path, p.duration, p.container_fps, self.name()
        site = is_url(src) and p.stream_open_filename != src  # yt-dlp가 찾아 준 영상 (영상·소리가 따로라 ffmpeg로 못 자름)
        self.export_src = src
        d = self.export_dlg = tk.Toplevel(self.root)
        d.title('구간 내보내기')
        d.transient(self.root)
        d.resizable(False, False)
        f = ttk.Frame(d, padding=16)
        f.pack(fill='both')
        ttk.Label(f, text=src_name).grid(row=0, column=0, columnspan=3, sticky='w', pady=(0, 10))
        a, b = p.ab_loop_a, p.ab_loop_b  # [ ]로 정한 구간, 없으면 현재 위치부터 끝까지
        a = a if isinstance(a, float) else (p.time_pos or 0)
        b = b if isinstance(b, float) else p.duration
        va, vb = tk.StringVar(d, fmt(min(a, b))), tk.StringVar(d, fmt(max(a, b)))
        for r, (label, v) in enumerate((('시작', va), ('끝 (이 프레임까지 포함)', vb)), 1):
            ttk.Label(f, text=label).grid(row=r, column=0, sticky='w', padx=(0, 10), pady=3)
            ttk.Entry(f, textvariable=v, width=16).grid(row=r, column=1, sticky='w')
            ttk.Button(f, text='현재 위치', command=lambda v=v: v.set(fmt(self.p.time_pos or 0))).grid(
                row=r, column=2, sticky='w', padx=(6, 0))
        info = ttk.Label(f, foreground='#666')
        info.grid(row=3, column=0, columnspan=3, sticky='w', pady=(4, 8))

        def update_info(*_):
            try:
                x, y = parse_time(va.get()), parse_time(vb.get())
                fps = self.p.container_fps or 0
                info.config(text=f'길이 {fmt(max(y - x, 0))}' + (f' · {round((y - x) * fps) + 1}프레임' if fps and y > x else ''))
            except ValueError:
                info.config(text='시간은 00:01:23.456 또는 83.5 처럼 적어 주세요')
        va.trace_add('write', update_info)
        vb.trace_add('write', update_info)
        update_info()
        mode, subs, ff = tk.StringVar(d, 'exact'), tk.BooleanVar(d, False), find_ffmpeg()
        ttk.Radiobutton(f, text='정확히 자르기: 프레임 단위로 정확, 다시 인코딩 (H.264 고화질 mp4, 조금 느림)',
                        variable=mode, value='exact').grid(row=4, column=0, columnspan=3, sticky='w')
        ttk.Radiobutton(f, text='빠르게 자르기: 무손실·즉시, 키프레임 단위라 앞뒤가 조금 달라질 수 있음'
                        + ('  (사이트 영상은 사용 불가)' if site else '' if ff else '  (ffmpeg가 없어 사용 불가)'),
                        variable=mode, value='copy', state='normal' if ff and not site else 'disabled').grid(row=5, column=0, columnspan=3, sticky='w', pady=(2, 0))
        ttk.Checkbutton(f, text='자막을 영상에 입히기 (정확히 자르기만)', variable=subs).grid(
            row=6, column=0, columnspan=3, sticky='w', pady=(6, 0))
        self.export_bar = ttk.Progressbar(f, length=460, maximum=100)
        self.export_bar.grid(row=7, column=0, columnspan=3, sticky='we', pady=(12, 4))
        self.export_msg = ttk.Label(f, text='')
        self.export_msg.grid(row=8, column=0, columnspan=2, sticky='w')
        btns = ttk.Frame(f)
        btns.grid(row=9, column=0, columnspan=3, sticky='e', pady=(10, 0))

        def go():
            try:
                x, y = parse_time(va.get()), parse_time(vb.get())
            except ValueError:
                return update_info()
            if not 0 <= x < y <= (src_dur or 0) + 0.001:
                return info.config(text='시작이 끝보다 앞이어야 하고, 영상 길이 안이어야 합니다')
            if is_url(src):  # 링크: 영상 제목으로 이름, 저장 위치는 '동영상' 폴더
                stem = re.sub(r'[\\/:*?"<>|\s]+', ' ', src_name).strip()[:80] or '영상'
                ext = os.path.splitext(urllib.parse.urlparse(src).path)[1].lower()
                ext, folder = ext if ext in VIDEO_EXT else '.mp4', os.path.join(os.path.expanduser('~'), 'Videos')
            else:
                (stem, ext), folder = os.path.splitext(os.path.basename(src)), os.path.dirname(src)
            ext = '.mp4' if mode.get() == 'exact' else ext
            out = filedialog.asksaveasfilename(
                parent=d, title='내보낼 파일 이름', initialfile=f'{stem} {fmt(x)}-{fmt(y)}'.replace(':', '.') + ext,
                initialdir=folder if os.path.isdir(folder) else None, defaultextension=ext,
                filetypes=[('동영상', '*' + ext)])
            if out:
                self.start_export(src, x, y, mode.get() == 'exact', os.path.normpath(out), subs.get(), src_fps)
        self.export_go = ttk.Button(btns, text='내보내기...', command=go)
        self.export_go.pack(side='left')
        ttk.Button(btns, text='닫기 (내보내는 중이면 취소)', command=self.close_export).pack(side='left', padx=(6, 0))
        d.protocol('WM_DELETE_WINDOW', self.close_export)
        d.bind('<Escape>', lambda e: self.close_export())

    def export_status(self, text):
        if self.export_dlg is not None and self.export_dlg.winfo_exists():
            self.export_msg.config(text=text)
        else:
            self.p.show_text(text, 3000)

    def start_export(self, src, a, b, exact, out, subs=False, fps=None):
        """구간 [a, b]를 out으로 저장 (b 프레임 포함). fps는 src의 값. 시작했으면 True."""
        if self.export:
            return False
        if os.path.normcase(os.path.abspath(out)) == os.path.normcase(os.path.abspath(src)):
            self.export_status('원본 파일에는 덮어쓸 수 없습니다. 다른 이름을 고르세요')
            return False
        import subprocess, tempfile
        live = self.live and src == self.live.url
        end = b + 1.25 / (fps or self.p.container_fps or 30)  # 끝 프레임까지 포함 (프레임이 '끝나는' 시각 기준으로 잘리므로)
        self.export_seq = jid = getattr(self, 'export_seq', 0) + 1  # 작업 번호: 취소된 이전 작업의 늦은 완료 신호를 걸러냄
        x = self.export = {'id': jid, 'out': out, 'tmp': None, 'a': a, 'end': end, 'cur': a, 'cancel': False}
        try:
            # 같은 폴더에 운영체제가 새로 만든 임시 파일: 원본이나 기존 파일과 이름이 절대 겹치지 않음. 성공해야 out으로 바꿈
            stem, ext = os.path.splitext(os.path.basename(out))
            fd, x['tmp'] = tempfile.mkstemp(prefix=f'.{stem}.', suffix=f'.part{ext}', dir=os.path.dirname(out) or '.')
            os.close(fd)
            tmp = x['tmp']
            if exact:  # mpv 엔진으로 다시 인코딩: 정확 탐색이라 프레임 단위로 맞음
                e = x['mpv'] = mpv.MPV(
                    o=tmp, start=str(a), end=str(end), ovc='libx264', ovcopts='crf=18,preset=veryfast',
                    oac='aac', oacopts='b=192k', hr_seek='yes', idle='no', keep_open='no', osd_level=0,
                    resume_playback='no', sub_auto='fuzzy' if subs else 'no', sid='auto' if subs else 'no',
                    **YTDL,  # 사이트 링크는 이 엔진도 yt-dlp로 같은 화질을 다시 찾음
                    **({'demuxer_lavf_o': LIVE_OPT} if live else {}))
                # 종료 사유(0 = 정상 끝)는 콜백 안에서만 읽을 수 있어 바로 꺼내 넘김
                e.event_callback('end-file')(lambda ev: self.q.put(('export-done', jid, ev.data.reason)))
                e.loadfile(src)
            else:  # ffmpeg 스트림 복사: 무손실이지만 키프레임 단위
                proc = x['proc'] = subprocess.Popen(
                    [find_ffmpeg(), '-hide_banner', '-nostdin', '-v', 'error', '-y', '-ss', f'{a:.3f}']
                    + (re.sub(r'(\w+)=(\w+),?', r'-\1 \2 ', LIVE_OPT).split() if live else []) + ['-i', src,
                     '-t', f'{end - a:.3f}', '-map', '0:v:0?', '-map', '0:a?', '-c', 'copy',
                     '-avoid_negative_ts', 'make_zero', '-progress', 'pipe:1', '-nostats', tmp],
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,  # 한 줄기로 읽어야 오류 출력이 쌓여 멈추는 일이 없음
                    text=True, encoding='utf-8', errors='replace', creationflags=0x08000000)  # 콘솔 창 안 띄움

                def watch():
                    tail = []
                    for line in proc.stdout:
                        if line.startswith('out_time_us='):
                            try:
                                x['cur'] = a + int(line.split('=', 1)[1]) / 1e6
                            except ValueError:
                                pass
                        elif '=' not in line and line.strip():  # 진행 상황(키=값)이 아닌 줄은 오류 메시지
                            tail = (tail + [line.strip()])[-3:]
                    proc.wait()
                    x['err'] = ' '.join(tail)[-300:]
                    self.q.put(('export-done', jid, proc.returncode))
                threading.Thread(target=watch, daemon=True).start()
        except Exception as ex:
            self.export = None
            if x['tmp'] and os.path.exists(x['tmp']):
                os.remove(x['tmp'])
            self.export_status(f'내보내기를 시작하지 못했습니다: {ex}')
            return False
        if self.export_dlg is not None and self.export_dlg.winfo_exists():
            self.export_go.config(state='disabled')
        self.export_status('내보내는 중...')
        return True

    def export_progress(self):
        x = self.export
        try:
            cur = x['mpv'].time_pos if 'mpv' in x else x['cur']
        except Exception:
            cur = None
        if cur is not None and self.export_dlg is not None and self.export_dlg.winfo_exists():
            self.export_bar['value'] = max(0, min(100, (cur - x['a']) / max(x['end'] - x['a'], 1e-6) * 100))

    def export_done(self, jid=None, code=None):
        """jid·code: 끝난 작업 번호와 결과(mpv 종료 사유 또는 ffmpeg 종료 코드, 0이면 성공). 취소면 둘 다 None."""
        x = self.export
        if not x or (jid is not None and jid != x['id']):
            return  # 이미 끝났거나 취소된 이전 작업의 늦은 신호
        err = x.get('err', '')
        try:
            if 'mpv' in x:
                x['mpv'].terminate()  # 파일 마무리 쓰기까지 기다림
            ok = not x['cancel'] and code == 0
            ok = ok and os.path.isfile(x['tmp']) and os.path.getsize(x['tmp']) > 1000
            if ok:
                os.replace(x['tmp'], x['out'])
        except OSError as ex:
            ok, err = False, str(ex)
        finally:
            self.export = None  # 파일 정리가 다 끝난 뒤에야 '내보내는 중 아님'
        if not ok and not x['cancel'] and 'mpv' in x and code != 0:
            err = err or f'(mpv 종료 사유 {code})'
        if not ok and os.path.exists(x['tmp']):
            try:
                os.remove(x['tmp'])
            except OSError:
                pass
        x['ok'], x['err'], x['code'] = ok, err, code
        self.last_export = x
        if self.export_dlg is not None and self.export_dlg.winfo_exists():
            self.export_go.config(state='normal')
            self.export_bar['value'] = 100 if ok else 0
        if ok:
            self.export_status(f'완료: {os.path.basename(x["out"])}')
            if self.export_dlg is not None and self.export_dlg.winfo_exists():
                import subprocess
                ttk.Button(self.export_msg.master, text='폴더에서 보기',
                           command=lambda: subprocess.Popen(f'explorer /select,"{x["out"]}"')).grid(
                    row=8, column=2, sticky='e')
        else:
            self.export_status('취소했습니다' if x['cancel'] else f'내보내기 실패 {err}')
        if self.p.path != getattr(self, 'export_src', None) and self.export_dlg is not None and self.export_dlg.winfo_exists():
            # 내보내는 동안 다른 영상이 열렸으면 결과만 화면에 알리고 창을 닫음 (이전 영상 기준 창으로 다시 내보내지 않게)
            self.export_dlg.destroy()
            self.p.show_text(f'완료: {os.path.basename(x["out"])}' if ok else '내보내기 실패', 3000)

    def cancel_export(self):
        x = self.export
        if not x:
            return
        x['cancel'] = True
        if 'proc' in x:
            x['proc'].terminate()
            try:
                x['proc'].wait(5)
            except Exception:
                pass
        self.export_done()  # 임시 파일 정리 (감시 스레드가 늦게 보내는 export-done은 무시됨)

    def close_export(self):
        self.cancel_export()
        if self.export_dlg is not None and self.export_dlg.winfo_exists():
            self.export_dlg.destroy()
        self.root.focus_force()

    def quit(self):
        if self.closed:
            return
        self.closed = True
        try:
            if self.export:
                self.cancel_export()  # 반쯤 쓴 임시 파일 정리
            self.save()
            self.p.terminate()  # 재생 위치는 resume.lua가 저장
        finally:
            self.root.destroy()


# ---- 자체검사 ----
def selftest(app, video, tmp, real_input):
    p, results = app.p, []
    p.screenshot_dir = p.watch_later_dir = tmp  # 사용자 캡처 폴더·이어 보기 기록은 건드리지 않음

    def check(name, cond):
        if callable(cond):  # PC가 바쁠 때를 위해 최대 3초까지 조건이 맞기를 기다림
            for _ in range(30):
                if cond():
                    break
                time.sleep(0.1)
            cond = cond()
        results.append(bool(cond))
        print(('PASS ' if cond else 'FAIL ') + name, flush=True)

    def press(k, wait=0.4):
        p.command('keypress', k)
        time.sleep(wait)

    def ui(fn, wait=0.4):  # tk 작업은 tk 스레드에서
        app.q.put(('call', fn))
        time.sleep(wait)

    def frame():
        return p.estimated_frame_number

    check('키 변환', tk_to_mpv(0x46, 0) == 'f' and tk_to_mpv(0x46, 0x2) == 'f'  # Caps Lock
          and tk_to_mpv(0x27, 0x4) == 'Ctrl+RIGHT' and tk_to_mpv(0x27, 0x20004) == 'Ctrl+Alt+RIGHT'
          and tk_to_mpv(0x48, 0x20000) == 'Alt+h' and tk_to_mpv(0xDB, 0x1) == '{' and tk_to_mpv(0xBC, 0x1) == '<'
          and tk_to_mpv(0x27, 0x1) == 'Shift+RIGHT'
          and tk_to_mpv(0xDC, 0) == '\\' and tk_to_mpv(0x75, 0x4) == 'Ctrl+F6' and tk_to_mpv(0x10, 1) is None)
    names = {k for _, items in keymap(app.cfg) for k, _, _ in items}
    check(f'단축키 {len(names)}개, 중복 없음', len(names) == sum(len(i) for _, i in keymap(app.cfg)))
    check('자연 정렬', sorted(['b10', 'b2', 'A1'], key=natkey) == ['A1', 'b2', 'b10'])
    blocker = os.path.join(tmp, '폴더 대신 파일')
    open(blocker, 'w').close()
    check('저장 위치: 쓸 수 있으면 exe 옆 data, 못 쓰면 %APPDATA%',
          data_dir(tmp) == os.path.join(tmp, 'data') and data_dir(blocker) == OLD_APPDIR)
    # 기본 앱 등록: 실제 확장자·이름은 건드리지 않게 검사 전용 이름으로 등록했다가 지움
    fake, ext, pid, appn = os.path.join(tmp, 'FPSelfTest.exe'), '.fpselftest', 'FramePlayer.SelfTest', 'FramePlayerSelfTest'
    try:
        register_assoc(fake, (ext,), pid, appn)
        reg_ok = (reg_get(fr'{CLASSES}\{pid}\shell\open\command') == open_command(fake)
                  and reg_get(fr'{CLASSES}\{ext}\OpenWithProgids', pid) == ''
                  and reg_get(fr'Software\{appn}\Capabilities\FileAssociations', ext) == pid
                  and reg_get(r'Software\RegisteredApplications', appn) == fr'Software\{appn}\Capabilities'
                  and reg_get(fr'{CLASSES}\Applications\FPSelfTest.exe\SupportedTypes', ext) == '')
    finally:
        unregister_assoc('FPSelfTest.exe', (ext,), pid, appn)
        gone = (reg_get(fr'{CLASSES}\{pid}\shell\open\command') is None and reg_get(fr'{CLASSES}\{ext}\OpenWithProgids', pid) is None
                and reg_get(r'Software\RegisteredApplications', appn) is None
                and reg_get(fr'{CLASSES}\Applications\FPSelfTest.exe', 'FriendlyAppName') is None)
        reg_del_tree(fr'{CLASSES}\{ext}')  # 검사용으로 만든 확장자 키 정리
    check('기본 앱 등록 → 해제 (검사 전용 이름으로)', reg_ok and gone)
    dib = frame_dib({'format': 'bgr0', 'w': 2, 'h': 2, 'stride': 12, 'data': bytes(range(24))})
    check('클립보드 이미지 변환 (아래 줄부터, 알파 255)', len(dib) == 56 and dib[40:48] == bytes([12, 13, 14, 255, 16, 17, 18, 255]))
    import subprocess
    r = subprocess.run([YTDLP, '--version'], capture_output=True, timeout=60, creationflags=0x08000000)  # exe 안에서도 실행되는지
    check(f'yt-dlp 실행 ({r.stdout.decode().strip()})', r.returncode == 0)
    check('새 버전 비교', newer('v1.10.0', '1.9.9') and not newer('v1.1.0', '1.1.0') and not newer('1.0.9', '1.1.0'))
    check('링크 구분 (치지직·유튜브)', CHZZK.match('https://chzzk.naver.com/video/16855388')[1] == 'video'
          and CHZZK.match('https://m.chzzk.naver.com/live/abc12')[2] == 'abc12' and not CHZZK.match('https://chzzk.naver.com/abc')
          and all(map(YOUTUBE.match, ('https://www.youtube.com/watch?v=x', 'https://youtu.be/x?si=y', 'https://m.youtube.com/live/x',
                                      'https://www.youtube.com/@채널/live'))) and not YOUTUBE.match('https://www.youtube.com/@채널/videos'))
    bad = os.path.join(tmp, 'bad.json')
    with open(bad, 'w', encoding='utf-8') as f:
        json.dump({'seek1': 'x', 'seek2': -5, 'sub_size': 500, 'ontop': 'weird', 'recent': ['a', 3],
                   'end_action': 'next', 'volume': 55}, f)
    c = load_cfg(bad)
    check('잘못된 설정 파일은 무시', c['seek1'] == 5 and c['seek2'] == 30 and c['sub_size'] == 42 and c['ontop'] == 'never'
          and c['recent'] == ['a'] and c['end_action'] == 'next' and c['volume'] == 55)

    app.q.put(('load', video))
    for _ in range(50):
        if p.duration:
            break
        time.sleep(0.1)
    check('파일 열기', p.duration)
    check('이어 보기 기록이 없는 파일은 묻지 않고 바로 재생', lambda: p.pause is False and app.resume_dlg is None)
    time.sleep(0.5)

    def want_width():  # 영상 원본 너비 (화면보다 크면 화면에 맞춘 크기, 최소 창 너비보다 작으면 최소 너비)
        r = app.root
        return max(r.minsize()[0], min(p.dwidth, int(r.winfo_screenwidth() * 0.9),
                                       int((r.winfo_screenheight() * 0.85 - app.ctrl.winfo_height()) * p.dwidth / p.dheight)))
    check(f'열면 창이 영상 해상도에 맞춰짐 (영상 영역 {app.video.winfo_width()}x{app.video.winfo_height()}, '
          f'영상 {p.dwidth}x{p.dheight}, 최소 너비 {app.root.minsize()[0]})', abs(app.video.winfo_width() - want_width()) <= 2)
    fps = p.container_fps
    texts = [re.search(r'show-text "(.*)"', cmd)[1] for _, items in keymap(app.cfg) for _, cmd, _ in items if 'show-text' in cmd]
    shown = [p.command('expand-text', t) for t in texts]
    english = [s for s in shown if re.search(r'\b(yes|no|Original|error)\b', s)]
    check(f'화면 메시지 {len(texts)}개 모두 한글 ({shown[:3]}...)', not english or print('영어 남음:', english))
    p.pause = True
    p.command('seek', 0, 'absolute+exact')
    time.sleep(0.5)
    for _ in range(3):
        press('f')
    check(f'다음 프레임 3번 → 3 (실제 {frame()})', frame() == 3)
    press('d', 1)
    check(f'이전 프레임 → 2 (실제 {frame()})', frame() == 2)
    app.on_key(type('E', (), {'keycode': 0x46, 'state': 0})())
    time.sleep(0.4)
    check(f'키 입력 처리 F → 3 (실제 {frame()})', frame() == 3)
    ui(lambda: app.seek_text('#100'), 0.8)
    check(f'G: #100 프레임으로 (실제 {frame()})', frame() == 100)
    ui(lambda: app.seek_text('0:07.5'), 0.8)
    check(f'G: 0:07.5 로 (실제 {p.time_pos:.3f})', abs(p.time_pos - 7.5) < 1 / fps)
    press('c')
    press('z')
    press('z')
    check(f'Z: 기본/이전 속도 (실제 {p.speed:.2f})', lambda: abs(p.speed - 1.1) < 1e-6)
    press('z')
    p.command('seek', 0, 'absolute+exact')
    time.sleep(0.4)
    press('RIGHT', 0.8)
    check(f'→ 5초 (실제 {p.time_pos:.3f}, {fps:.5g}fps)', abs(p.time_pos - 5) < 1 / fps)
    ui(lambda: app.set('seek1', 3))
    press('RIGHT', 0.8)
    check(f'환경 설정 이동 시간 3초 반영 (실제 {p.time_pos:.3f})', abs(p.time_pos - 8) < 1 / fps)
    ui(lambda: app.set('seek1', 5))
    press('Shift+RIGHT', 0.8)
    check(f'Shift+→ 60초 → 끝에서 멈춤 (실제 {p.time_pos:.2f})', p.time_pos > p.duration - 1)
    press('BS', 0.8)
    check('Backspace 처음으로', p.time_pos < 1 / fps)
    press('e')
    press('e')
    check(f'E 명도 +2 (실제 {p.brightness})', lambda: p.brightness == 2)
    press('q')
    check('Q 영상 속성 초기화', lambda: p.brightness == 0 and app.cfg['brightness'] == 0)
    press('Ctrl+z', 0.8)
    check(f'Ctrl+Z 좌우 반전 (vf {[f["name"] for f in p.vf]})', lambda: any(f['name'] == 'hflip' for f in p.vf))
    press('Ctrl+z')
    press('Alt+h')
    vis = p['sub-visibility']
    press('Alt+h')
    check('Alt+H 자막 보이기 전환', vis is False and p['sub-visibility'] is True)
    # tk 바인딩을 거치는 키 이벤트 (Alt 조합이 tk 기본 메뉴 이동에 먹히지 않는지)
    ui(lambda: (app.root.focus_force(), app.root.event_generate('<KeyPress>', keycode=0x48, keysym='h', state=0x20000)), 0.6)
    check('tk 이벤트 Alt+H → 자막 숨김', p['sub-visibility'] is False)
    ui(lambda: app.root.event_generate('<KeyPress>', keycode=0x48, keysym='h', state=0x20000), 0.6)
    has_sub = any(t['type'] == 'sub' for t in p.track_list)
    press('.')
    check(f'. 자막 싱크 -0.5 (자막 {"있음" if has_sub else "없음"}, 실제 {p.sub_delay})',
          lambda: not has_sub or abs(p.sub_delay + 0.5) < 1e-6)
    press('/')
    press('<')
    check(f'Shift+, 소리 싱크 +0.05 (실제 {p.audio_delay})', lambda: abs(p.audio_delay - 0.05) < 1e-6)
    press('?')
    press('Ctrl+t')
    check('Ctrl+T 항상 위에', lambda: app.cfg['ontop'] == 'always' and app.topmost
          and app.root.attributes('-topmost'))
    for _ in range(3):
        press('Ctrl+t')
    check('Ctrl+T 4번이면 원래대로', app.cfg['ontop'] == 'never' and not app.topmost)
    ui(app.toggle_ontop)
    check('📌 버튼 켜기', app.cfg['ontop'] == 'always' and app.topmost)
    ui(app.toggle_ontop)
    check('📌 버튼 끄기', app.cfg['ontop'] == 'never' and not app.topmost)

    p.pause = True
    p.command('seek', 2, 'absolute+exact')
    time.sleep(0.5)
    n, pb = frame(), p.pause
    ui(app.click, 0.3)  # 첫 클릭으로 재생됐다가
    ui(app.double_click, 0.8)  # 더블클릭으로 원래 프레임·정지 상태 + 전체 화면
    check(f'더블클릭 → 전체 화면, 같은 프레임 {n} → {frame()} (클릭 전 정지 {pb}, 기억한 상태 {getattr(app, "before", None)}, '
          f'정지 {p.pause}, 전체 화면 {app.fs})', app.fs and p.pause and frame() == n)
    press('ESC')
    check('Esc 전체 화면 해제', lambda: not app.fs)
    press('1', 0.8)
    press('2', 0.8)
    check(f'1 → 2: 원본 크기 창 (너비 {app.video.winfo_width()}, 기대 {want_width()})', abs(app.video.winfo_width() - want_width()) <= 2)
    ui(lambda: app.set('ontop', 'always'))  # 아래 스크린샷이 다른 창에 가리지 않게

    press('[')
    press('RIGHT', 0.8)
    press(']')
    check('구간 반복 설정', isinstance(p.ab_loop_a, float) and isinstance(p.ab_loop_b, float))
    press('\\')
    off = p.ab_loop_a == 'no'
    press('\\')
    check('\\ 구간 반복 해제 → 다시 사용', off and isinstance(p.ab_loop_a, float))
    press('\\')
    ui(lambda: setattr(app, 'path', 'other'), 0.3)  # 파일이 바뀐 것처럼
    press('\\')
    check('다른 파일에서는 \\ 가 이전 구간을 되살리지 않음', p.ab_loop_a == 'no')
    press('[')
    press('RIGHT', 0.8)
    press(']')
    press('{')
    check('Shift+[ 시작 위치만 해제', p.ab_loop_a == 'no' and isinstance(p.ab_loop_b, float))
    press('}')
    check('Shift+] 끝 위치 해제', p.ab_loop_b == 'no')

    ui(app.settings, 0.8)
    shots = []
    for i in range(app.nb.index('end')):
        ui(lambda i=i: app.nb.select(i), 0.4)
        shots.append(grab(app.dlg, os.path.join(os.environ.get('TEMP', '.'), f'frameplayer-settings-{i}.png')))
    ui(lambda: app.nb.select(2))
    press('e')
    ui(app.settings, 0.8)  # F5 다시 누르기: 같은 탭에 단축키로 바뀐 값까지 반영
    check(f'F5 다시 누르면 같은 탭·바뀐 값으로 새로 그림 (탭 {app.nb.index("current")}, 명도 {app.cfg["brightness"]})',
          app.nb.index('current') == 2 and app.cfg['brightness'] == 1)
    press('q')
    ui(app.close_settings, 0.6)
    saved = load_cfg(app.cfg_file)
    check('환경 설정 창 열고 닫으면 저장', os.path.isfile(app.cfg_file) and saved['seek1'] == 5)
    ui(app.help, 0.8)
    grab(app.helpw, os.path.join(os.environ.get('TEMP', '.'), 'frameplayer-help.png'))
    ui(app.helpw.destroy)
    ui(lambda: app.build_menu().destroy())
    check('오른쪽 클릭 메뉴 만들기', True)

    press('Ctrl+e', 1.5)
    new = [f for f in os.listdir(tmp) if f.endswith('.png')]
    check(f'Ctrl+E 캡처 저장 {new}', len(new) == 1)
    saved_pos = p.time_pos
    press('PGDWN', 1.5)
    check(f'PgDn 다음 파일 ({p.filename})', p.filename and p.filename != os.path.basename(video))
    # 탐색기에서 끌어다 놓은 것과 같은 WM_DROPFILES 메시지를 보냄
    k, u, W = ctypes.windll.kernel32, ctypes.windll.user32, ctypes.wintypes
    k.GlobalAlloc.restype = k.GlobalLock.restype = ctypes.c_void_p
    k.GlobalLock.argtypes = k.GlobalUnlock.argtypes = [ctypes.c_void_p]
    u.PostMessageW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM]
    ui(lambda: app.set('autoplay', False))  # 이어 보기 위치를 정확히 비교하려고 열고 멈추게
    data = struct.pack('<IiiII', 20, 0, 0, 0, 1) + video.encode('utf-16-le') + b'\0' * 4  # DROPFILES + 경로 목록
    h = k.GlobalAlloc(0x42, len(data))
    ctypes.memmove(k.GlobalLock(h), data, len(data))
    k.GlobalUnlock(h)
    u.PostMessageW(app.root.winfo_id(), 0x233, h, 0)
    time.sleep(1.5)
    check(f'끌어다 놓기로 열기 ({p.filename})', p.filename == os.path.basename(video))
    temp = os.environ.get('TEMP', '.')
    check(f'이어 보기 팝업이 뜨고 답하기 전엔 멈춤 (정지 {p.pause})',
          app.resume_dlg is not None and app.resume_dlg.winfo_exists() and p.pause is True)
    grab(app.resume_dlg, os.path.join(temp, 'frameplayer-resume.png'))
    ui(lambda: app.resume_choose(True), 0.8)
    check(f'[이어서 보기] → 전에 보던 위치 {saved_pos:.3f} → {p.time_pos:.3f}',
          abs(p.time_pos - saved_pos) < 1 / fps and not app.resume_dlg.winfo_exists())
    app.q.put(('load', video))
    time.sleep(1.5)
    check('같은 파일을 다시 열어도 팝업', app.resume_dlg.winfo_exists())
    ui(lambda: app.resume_choose(False), 0.8)
    check(f'[처음부터] → {p.time_pos:.3f}', p.time_pos < 1 / fps)
    check('최근 파일 기록', app.cfg['recent'][:2] == [video, app.cfg['recent'][1]] and len(app.cfg['recent']) == 2)

    def wait_export():
        for _ in range(600):
            if not app.export:
                return
            time.sleep(0.1)

    def probe(path):  # 내보낸 파일을 따로 열어 길이(초) 확인
        c = mpv.MPV(vo='null', ao='null', idle=True)
        try:
            c.loadfile(path)
            for _ in range(50):
                if c.duration:
                    break
                time.sleep(0.1)
            return c.duration or 0
        finally:
            c.terminate()

    def count_frames(path):  # 영상 프레임을 실제로 하나씩 셈 (ffprobe 필요, 없으면 None)
        import subprocess
        fp = os.path.join(os.path.dirname(find_ffmpeg() or ''), 'ffprobe.exe')
        if not os.path.isfile(fp):
            return None
        r = subprocess.run([fp, '-v', 'error', '-count_frames', '-select_streams', 'v:0', '-show_entries',
                            'stream=nb_read_frames', '-of', 'csv=p=0', path], capture_output=True, text=True)
        return int(r.stdout.strip() or 0)
    na, nb = round(2 * fps), round(4 * fps)  # 프레임 경계에 맞춘 2초·4초
    out = os.path.join(tmp, '자른 구간.mp4')
    ui(lambda: app.start_export(video, na / fps, nb / fps, True, out), 0.2)
    wait_export()
    n = count_frames(out) if os.path.isfile(out) else 0
    if n is None:
        print('SKIP 프레임 수 검사: ffprobe 없음', flush=True)
        n = nb - na + 1 if 1.5 < probe(out) < 3 else 0
    parts = [f for f in os.listdir(tmp) if '.part.' in f]
    check(f'정확히 자르기: {na}~{nb}번 프레임 → {n}프레임 (기대 {nb - na + 1}), 임시 파일 {parts}',
          n == nb - na + 1 and not parts)
    out3 = os.path.join(tmp, '취소 후 다시.mp4')
    ui(lambda: (app.start_export(video, 0.0, 6.0, True, out3), app.cancel_export(),
                app.start_export(video, na / fps, nb / fps, True, out3)), 0.2)  # 취소하자마자 다시 시작
    wait_export()
    n3 = count_frames(out3) if os.path.isfile(out3) else 0
    last = getattr(app, 'last_export', {})
    check(f'취소 직후 다시 내보내기: 이전 작업 신호에 안 끊김 ({n3}프레임, 성공 {last.get("ok")}, {last.get("err", "")})',
          os.path.isfile(out3) and (n3 is None or n3 == nb - na + 1) and not [f for f in os.listdir(tmp) if '.part.' in f])
    if find_ffmpeg():
        out2 = os.path.join(tmp, '무손실.mp4')
        ui(lambda: app.start_export(video, 2.0, 4.0, False, out2), 0.2)
        wait_export()
        d = probe(out2) if os.path.isfile(out2) else 0
        check(f'빠르게(무손실) 자르기: 길이 {d:.2f}초', 1.5 < d < 6)
    res = []
    ui(lambda: res.append(app.start_export(video, 2.0, 4.0, True, video)))
    check('원본 파일에 덮어쓰기는 막음', res == [False] and os.path.getsize(video) > 100000)
    p.command('set', 'ab-loop-a', '2')
    p.command('set', 'ab-loop-b', '4')
    ui(app.export_dialog, 0.8)
    grab(app.export_dlg, os.path.join(temp, 'frameplayer-export.png'))
    ui(app.close_export)
    p.command('set', 'ab-loop-a', 'no')
    p.command('set', 'ab-loop-b', 'no')

    # 링크로 열기·자르기: 이 PC 안에서만 도는 웹 서버로 (인터넷·yt-dlp 없이)
    import functools, http.server

    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):  # exe에는 stderr가 없음
            pass

        def send_head(self):  # 실제 웹 서버처럼 중간부터 받기(Range) 지원: 없으면 mp4를 못 엶
            path, m = self.translate_path(self.path), re.match(r'bytes=(\d+)-(\d*)', self.headers.get('Range', ''))
            if not m or not os.path.isfile(path):
                return super().send_head()
            size, a = os.path.getsize(path), int(m[1])
            b = int(m[2]) if m[2] else size - 1
            f = open(path, 'rb')
            f.seek(a)
            self.send_response(206)
            for k, v in (('Content-Type', 'video/mp4'), ('Content-Range', f'bytes {a}-{b}/{size}'),
                         ('Content-Length', str(b - a + 1)), ('Accept-Ranges', 'bytes')):
                self.send_header(k, v)
            self.end_headers()
            return f

        def handle(self):  # 플레이어가 받다가 끊는 건 정상
            try:
                super().handle()
            except OSError:
                pass
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Quiet, directory=os.path.dirname(video)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f'http://127.0.0.1:{srv.server_port}/{urllib.parse.quote(os.path.basename(video))}'
    try:
        check('is_url', is_url(url) and is_url('https://youtu.be/x') and not is_url(video) and not is_url('C:/a.mp4'))
        ui(lambda: (app.root.clipboard_clear(), app.root.clipboard_append(url)))
        press('Ctrl+v', 1.5)
        check(f'Ctrl+V 복사한 링크 열기 (제목 {app.root.title()!r})',
              lambda: p.path == url and p.duration and app.root.title().startswith(os.path.basename(video)))
        p.pause = True
        p.command('seek', 0, 'absolute+exact')
        time.sleep(0.5)
        for _ in range(3):
            press('f')
        press('d', 1)
        check(f'링크에서 다음 프레임 3번 → 이전 1번 = 2 (실제 {frame()})', frame() == 2)
        out4 = os.path.join(tmp, '링크 구간.mp4')
        ui(lambda: app.start_export(url, na / fps, nb / fps, True, out4), 0.2)
        wait_export()
        n4 = count_frames(out4) if os.path.isfile(out4) else 0
        check(f'링크에서 정확히 자르기 → {n4}프레임 (기대 {nb - na + 1})', n4 == nb - na + 1 or (n4 is None and 1.5 < probe(out4) < 3))
        app.ytdl_updated = True  # 검사에서는 yt-dlp 갱신(인터넷)을 하지 않음
        app.q.put(('load', url + '-없음.mp4'))
        for _ in range(150):  # 직접 못 열면 mpv가 yt-dlp로 한 번 더 시도해서 몇 초 걸림
            if app.load_error:
                break
            time.sleep(0.1)
        check(f'없는 링크는 실패 안내 ({app.load_error!r})', lambda: not p.path and '열지 못했습니다' in app.load_error)
        ui(lambda: app.root.clipboard_clear())
        press('Ctrl+v', 0.6)
        check('복사한 링크가 없으면 Ctrl+V는 아무것도 안 엶', not p.path)
    finally:
        srv.shutdown()
        srv.server_close()
    if find_ffmpeg():  # 유튜브 라이브 처음부터 보기: 1초짜리 조각을 주는 가짜 유튜브로 (인터넷 없이)
        import subprocess
        for t, codec in (('v', ['-c:v', 'libx264', '-preset', 'ultrafast', '-g', str(round(fps))]), ('a', ['-c:a', 'aac'])):
            subprocess.run([find_ffmpeg(), '-v', 'error', '-y', '-i', video, '-map', f'0:{t}:0', '-t', '14', *codec, '-f', 'hls', '-hls_time', '1',
                            '-hls_list_size', '0', '-hls_segment_type', 'fmp4', '-hls_fmp4_init_filename', t + 'i.mp4', '-hls_segment_filename',
                            t + '%d.m4s', t + '.m3u8'], cwd=tmp, creationflags=0x08000000)
        tube = {'head': 7, 'down': False, 'cut': True}

        class Tube(Quiet):
            def do_GET(self):
                if tube['down']:
                    return self.send_error(503)
                u = urllib.parse.urlparse(self.path)
                n, t = int(dict(urllib.parse.parse_qsl(u.query)).get('sq', tube['head'])), u.path[1:]
                body = b''.join(open(os.path.join(tmp, f), 'rb').read() for f in (t + 'i.mp4', f'{t}{n}.m4s'))
                body = body[int(re.match(r'bytes=(\d+)-', self.headers['Range'])[1]):]
                self.send_response(206)
                self.send_header('X-Head-Seqnum', str(tube['head']))
                if n % 2:  # 크기를 알려 줄 때도, 안 알려 줄 때도 있음
                    self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                if t == 'v' and n == 3 and tube['cut']:  # 한 번은 보내다가 끊음
                    tube['cut'], body = False, body[:len(body) // 2]
                self.wfile.write(body)

        class FakeLive(YtLive):
            def look_up(self):
                self.looked, self.expire, self.status, self.dur = time.time(), time.time() + 9e9, 'is_live', 1.0
                self.src, self.title = {t: f'http://127.0.0.1:{yt.server_port}/{t}?x=1' for t in 'va'}, '시험 라이브, [괄호]=기호 50%'
        yt = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Tube)
        threading.Thread(target=yt.serve_forever, daemon=True).start()
        link = 'https://www.youtube.com/watch?v=selftest'
        lv = FakeLive(link)
        ui(lambda: (setattr(app, 'loading', link), app.open_found(link, lv)), 0)
        check(f'라이브 팝업 (조각 {lv.first}~{lv.last})', lambda: app.resume_dlg.winfo_exists() and app.resume_dlg.title() == '라이브 방송')
        ui(lambda: app.resume_choose(True), 1)
        p.pause = True
        check(f'라이브 처음부터 (위치 {p.time_pos}, 길이 {p.duration}, {app.root.title()!r})',
              lambda: p.time_pos < 0.1 and abs(p.duration - 9) < 0.5 and app.root.title().startswith(lv.title))
        for k in 'fffd':
            press(k, 0.5)
        check(f'라이브에서 프레임 이동 → 2 (실제 {frame()})', frame() == 2)
        tube['down'] = True
        ui(lambda: p.command('seek', 5, 'absolute+exact'), 1.5)
        tube['down'] = False
        check('인터넷이 끊겼다 이어져도 찾던 장면으로', lambda: not p.seeking and abs(p.time_pos - 5) < 1 / fps)
        tube['head'] = 11
        time.sleep(2)
        ui(app.go_live, 0)
        check('실시간 버튼 → 새로 나온 분량까지 불러오고 재생',
              lambda: (p.duration or 0) > 12 and (p.time_pos or 0) > 1.5 and not p.pause and not p.seeking and app.live_btn.cget('fg') == ACCENT)
        out5 = os.path.join(tmp, '라이브 구간.mp4')
        ui(lambda: app.start_export(lv.url, na / fps, nb / fps, True, out5), 0.2)
        wait_export()
        n5 = count_frames(out5) if os.path.isfile(out5) else 0
        check(f'라이브에서 정확히 자르기 (전송이 한 번 끊긴 조각 포함) → {n5}프레임 (기대 {nb - na + 1})', n5 == nb - na + 1 and not tube['cut'])
        yt.shutdown()
        yt.server_close()
    app.q.put(('load', video))
    time.sleep(1.5)
    if app.resume_dlg is not None and app.resume_dlg.winfo_exists():
        ui(lambda: app.resume_choose(False), 0.8)
    ui(app.go_live)
    check('라이브가 아니면 실시간 버튼은 아무것도 안 바꿈', p.path == video and app.live_btn.cget('fg') == DIM)

    ui(lambda: app.set('end_action', 'next'))
    p.command('seek', -0.5, 'absolute+exact')
    p.pause = False
    time.sleep(2)
    check(f'재생 완료 동작: 다음 파일 ({p.filename})', p.filename != os.path.basename(video))
    ui(lambda: app.set('end_action', 'stop'))
    app.q.put(('load', video))
    time.sleep(1.5)
    check('바로 재생 끄면 열고 정지', p.pause is True and p.filename == os.path.basename(video))
    grab(app.root, shot_path)

    if real_input:
        real_input_checks(app, check, frame)
    app.result = all(results)


def grab(win, path):
    try:
        from PIL import ImageGrab
        u, r = ctypes.windll.user32, ctypes.wintypes.RECT()
        u.GetWindowRect(u.GetAncestor(win.winfo_id(), 2), ctypes.byref(r))  # 전체 화면 전환 뒤엔 바깥 창 핸들이 바뀜
        ImageGrab.grab((r.left, r.top, r.right, r.bottom), all_screens=True).save(path)
        return path
    except Exception as ex:
        print('스크린샷 실패:', ex)


def real_input_checks(app, check, frame):
    """실제 마우스·키보드 입력과 클립보드. 사용자가 쓰는 중이면 다른 프로그램에 입력될 수 있어 조건을 확인한다."""
    p, u = app.p, ctypes.windll.user32

    class LII(ctypes.Structure):
        _fields_ = [('cbSize', ctypes.c_uint), ('dwTime', ctypes.c_uint)]
    lii = LII(8, 0)
    u.GetLastInputInfo(ctypes.byref(lii))
    idle = (ctypes.windll.kernel32.GetTickCount() - lii.dwTime) / 1000
    if idle < 10:
        print(f'SKIP 실제 입력 검사: 사용자가 {idle:.0f}초 전에 입력함', flush=True)
        return
    r = ctypes.wintypes.RECT()

    def foreground():  # 전경이 아니면 키·클릭이 다른 프로그램으로 가므로 검사 중단
        top = u.GetAncestor(app.vid, 2)
        if u.GetForegroundWindow() != top:
            u.SetForegroundWindow(top)
            time.sleep(0.2)
            if u.GetForegroundWindow() != top:
                raise RuntimeError('플레이어 창을 전경으로 가져오지 못해 실제 입력 검사를 중단함')

    def tap(*vks):
        foreground()
        for v in vks:
            u.keybd_event(v, 0, 0, 0)
        for v in reversed(vks):
            u.keybd_event(v, 0, 2, 0)
        time.sleep(0.5)

    def click(times=1):
        foreground()
        u.SetCursorPos((r.left + r.right) // 2, (r.top + r.bottom) // 2)
        for _ in range(times):
            u.mouse_event(2, 0, 0, 0, 0)
            u.mouse_event(4, 0, 0, 0, 0)
            time.sleep(0.05)
        time.sleep(0.8)  # 다음 클릭과 더블클릭으로 묶이지 않게
    p.pause = True
    time.sleep(0.3)
    u.GetWindowRect(app.vid, ctypes.byref(r))
    n = frame()
    tap(0x46)
    check(f'[실제] F키 {n} → {frame()}', frame() == n + 1)
    tap(0x12, 0x48)
    check('[실제] Alt+H 자막 숨김', p['sub-visibility'] is False)
    tap(0x12, 0x48)
    tap(0x09)
    check('[실제] Tab 재생 정보 (포커스 이동 안 함)', app.root.focus_get() is not None)
    tap(0x09)
    click()
    check('[실제] 영상 클릭 → 재생', p.pause is False)
    click()
    check('[실제] 다시 클릭 → 일시 정지', p.pause is True)
    n = frame()
    click(2)
    check(f'[실제] 더블클릭 → 전체 화면, 같은 프레임 {n} → {frame()}', app.fs and frame() == n)
    tap(0x1B)
    check('[실제] Esc 전체 화면 해제', not app.fs)
    try:
        import subprocess
        before = subprocess.run(['powershell', '-NoProfile', '-Command', 'Get-Clipboard -Raw'], capture_output=True, text=True).stdout
        tap(0x11, 0x43)
        time.sleep(0.5)
        out = subprocess.run(['powershell', '-NoProfile', '-Command',
                              'Add-Type -AssemblyName System.Windows.Forms; $i=[Windows.Forms.Clipboard]::GetImage(); "$($i.Width)x$($i.Height)"'],
                             capture_output=True, text=True).stdout.strip()
        check(f'[실제] Ctrl+C 화면 복사 ({out})', out == f'{p.dwidth}x{p.dheight}')
        if before:  # 원래 클립보드 글자 되돌림
            subprocess.run(['powershell', '-NoProfile', '-Command', 'Set-Clipboard -Value $input'], input=before.rstrip('\r\n'), text=True)
    except Exception as ex:
        check(f'[실제] 클립보드 검사 오류 {ex}', False)


def run_selftest(app, video, tmp, real_input):
    try:
        selftest(app, video, tmp, real_input)
    except Exception:
        import traceback
        traceback.print_exc()
    finally:  # 검사가 도중에 죽어도 창은 닫힘
        app.q.put(('quit',))


shot_path = os.path.join(os.environ.get('TEMP', '.'), 'frameplayer-selftest.png')


def main():
    try:  # 고해상도 화면에서 흐릿하지 않게
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    root = tk.Tk()
    if '--selftest' in sys.argv:
        import shutil, tempfile
        tmp = tempfile.mkdtemp(prefix='frameplayer-test-')
        errors = []  # tk 콜백 안에서 난 오류도 실패로 침

        def on_error(*exc):
            import traceback
            errors.append(exc)
            traceback.print_exception(*exc)
        root.report_callback_exception = on_error
        app = App(root, os.path.join(tmp, 'settings.json'))  # 실제 설정 파일은 건드리지 않음
        app.vid, app.result = app.video.winfo_id(), False
        print('스크린샷:', shot_path)
        threading.Thread(target=run_selftest, args=(app, os.path.abspath(args[0]), tmp, '--input' in sys.argv),
                         daemon=True).start()
        root.mainloop()
        shutil.rmtree(tmp, ignore_errors=True)
        print(f'tk 콜백 오류 {len(errors)}개', flush=True)
        sys.exit(0 if app.result and not errors else 1)
    d = data_dir()
    if d != OLD_APPDIR and not os.path.exists(os.path.join(d, 'settings.json')) and os.path.isdir(OLD_APPDIR):
        try:  # 예전 버전이 %APPDATA%에 남긴 설정·이어 보기 기록을 한 번 옮겨 옴 (원래 것은 그대로 둠)
            import shutil
            shutil.copytree(OLD_APPDIR, d, dirs_exist_ok=True)
        except OSError:
            pass
    if getattr(sys, 'frozen', False):  # 포터블 폴더를 옮겼으면 등록된 '연결 프로그램' 경로를 새 위치로 고침
        cmd = reg_get(fr'{CLASSES}\{PROG_ID}\shell\open\command')
        if cmd and cmd != open_command(sys.executable):
            try:
                register_assoc(sys.executable)
            except OSError:
                pass
    app = App(root, os.path.join(d, 'settings.json'))
    if args:
        app.load(args[0] if is_url(args[0]) else os.path.abspath(args[0]))
    if app.cfg['check_update']:  # 자체검사에서는 안 함 (인터넷·팝업)
        root.after(3000, app.check_update)
    root.mainloop()


if __name__ == '__main__':
    main()
