"""Douyin home/workbench preview and transcript UI checks.
Vite must run on 127.0.0.1:5178. Requires Playwright and ffmpeg.
All API/platform/ASR requests are mocked; a local synthetic MP4 tests browser playback.
Run: python -P frontend/tests/douyin_preview_ui.py
"""
import sys,unittest,re,subprocess,tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from ui_regression import UIRegression,INFO,BASE,expect

def check(self):
    with tempfile.TemporaryDirectory(prefix='douyin-preview-ui-') as tmp:
        output=Path(tmp)/'fixture.mp4'
        subprocess.run(['ffmpeg','-y','-loglevel','error','-f','lavfi','-i','color=c=black:s=160x90:r=10','-f','lavfi','-i','sine=frequency=440:sample_rate=16000','-t','3','-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac','-movflags','+faststart',str(output)],check=True)
        fixture=output.read_bytes()
    info=dict(INFO,url='https://www.douyin.com/video/7715278343481986323',platform='Douyin',direct=dict(url='https://blocked.example/video.mp4'),audio_url='https://blocked.example/music.mp3')
    result=dict(text='测试视频字幕',timed_text='[00:00] 开场\n[00:01] 测试视频字幕',source='asr',cues=2,srt='')
    self.page.route('**/api/health',lambda r:r.fulfill(json=dict(ok=True,asr_enabled=True,ai_enabled=True)))
    self.page.route('**/api/parse',lambda r:r.fulfill(json=info))
    self.page.route('**/api/transcript',lambda r:r.fulfill(status=400,json=dict(code='NO_SUBTITLES',detail='无平台字幕')))
    self.page.route('**/api/transcription-session',lambda r:r.fulfill(json={}))
    self.page.route('**/api/transcriptions',lambda r:r.fulfill(json=dict(id='asr-test',status='queued')))
    self.page.route('**/api/transcriptions/asr-test',lambda r:r.fulfill(json=dict(id='asr-test',status='done',result=result)))
    downloads=[];blocked=[]
    def download(r):
        downloads.append(r.request.post_data_json)
        r.fulfill(json=dict(id='preview-'+str(len(downloads)),status='queued'))
    self.page.route('**/api/download',download)
    def job(r):
        ident=r.request.url.rsplit('/',1)[-1]
        r.fulfill(json=dict(id=ident,status='done',ready=True))
    self.page.route(re.compile(r'/api/jobs/preview-\d+$'),job)
    self.page.route('**/api/jobs/*/file',lambda r:r.fulfill(body=fixture,content_type='video/mp4',headers={'Accept-Ranges':'bytes'}))
    self.page.route('https://blocked.example/**',lambda r:(blocked.append(r.request.url),r.abort()))
    for path in ['/learn','/']:
        self.page.goto(BASE+path)
        self.page.get_by_role('textbox',name='视频链接或分享口令').fill(info['url'])
        self.page.get_by_role('button',name='进入学习工作台' if path=='/learn' else '立即解析',exact=True).click()
        video=self.page.locator('video:visible').first
        expect(video).to_have_attribute('src',re.compile(r'^/api/jobs/preview-\d+/file$'))
        self.page.wait_for_function('document.querySelector("video[src]")?.readyState >= 2')
        assert not blocked,blocked
        if path=='/learn':
            self.page.get_by_role('button',name='确认语音转文字（消耗识别额度）',exact=True).click()
            expect(self.page.get_by_role('button',name='00:01',exact=True)).to_be_visible()
            self.page.get_by_role('button',name='00:01',exact=True).click()
            assert video.evaluate('(v)=>v.currentTime')>=1
        else:
            expect(self.page.get_by_text('测试视频字幕',exact=True)).to_be_visible()
            audio=self.page.locator('audio:visible')
            expect(audio).to_have_attribute('src',re.compile(r'^/api/jobs/preview-\d+/file$'))
        old=video.get_attribute('src')
        video.dispatch_event('error')
        self.page.get_by_role('button',name='重新准备视频',exact=True).click()
        expect(video).not_to_have_attribute('src',old)
        expect(video).to_have_attribute('src',re.compile(r'^/api/jobs/preview-\d+/file$'))
        assert len(self.page.context.pages)==1
    print('Home/workbench: same-origin playable MP4, audio preview, transcript flow, local seek and retry passed')

UIRegression.test_douyin=check
r=unittest.TextTestRunner(verbosity=2).run(unittest.TestSuite([UIRegression('test_douyin')]))
raise SystemExit(not r.wasSuccessful())
