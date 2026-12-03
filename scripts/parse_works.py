#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
步骤 2｜解析：把作品资源取回本地并转成可评审的证据。

    python3 parse_works.py works.json                    # 全部解析
    python3 parse_works.py works.json --only doc,audio   # 只解析指定形态
    python3 parse_works.py works.json --dir data/parsed  # 指定落盘目录

支持：pdf / docx / pptx 正文提取（含逐字断行修复）、图片下载、
      音频本地转写（faster-whisper）、视频按 URL 直抽帧 + 音轨转写。

依赖（缺哪个跳过哪个，不会整体失败）：
    pip install pypdf python-docx python-pptx pillow
    pip install faster-whisper imageio-ffmpeg        # 音频 / 视频才需要
"""

import argparse
import json
import os
import re
import sys
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
EXT_DOC = ('.pdf', '.docx', '.pptx', '.txt', '.md')


# ---------------------------------------------------------------- 工具
def download(url, path, timeout=60):
    if os.path.exists(path) and os.path.getsize(path) > 0:
        return path
    os.makedirs(os.path.dirname(path), exist_ok=True)
    try:
        urllib.request.urlretrieve(url, path)
        return path
    except Exception as e:
        print(f'  [warn] 下载失败 {url[:60]}：{e}')
        return None


def ext_of(url):
    p = urllib.parse.urlparse(url).path.lower()
    for e in ('.pdf', '.docx', '.pptx', '.ppt', '.doc', '.mp3', '.wav', '.m4a',
              '.mp4', '.mov', '.png', '.jpg', '.jpeg', '.gif', '.webp', '.txt', '.md'):
        if p.endswith(e):
            return e
    return '.bin'


def fix_linebreak(text):
    """修复部分 PDF 导出的逐字断行（"腾\\n讯\\nW\\no\\nr\\nk"）。"""
    lines = [l for l in text.split('\n') if l.strip()]
    if not lines:
        return text
    avg = sum(len(l) for l in lines) / len(lines)
    if avg > 4:                       # 行长正常，不处理
        return text
    joined = ''.join(l.strip() for l in lines)
    return re.sub(r'([。！？；])', r'\1\n', joined)


# ---------------------------------------------------------------- 各类解析
def parse_doc(url, path):
    ext = ext_of(url)
    try:
        if ext == '.pdf':
            from pypdf import PdfReader
            r = PdfReader(path)
            raw = '\n'.join((p.extract_text() or '') for p in r.pages)
            return dict(ext='PDF', pages=len(r.pages), text=fix_linebreak(raw))
        if ext == '.docx':
            import docx
            d = docx.Document(path)
            return dict(ext='DOCX', pages=len(d.paragraphs),
                        text='\n'.join(p.text for p in d.paragraphs if p.text.strip()))
        if ext == '.pptx':
            from pptx import Presentation
            pr = Presentation(path)
            s = ''
            for sl in pr.slides:
                for sh in sl.shapes:
                    if sh.has_text_frame:
                        s += sh.text_frame.text + '\n'
            return dict(ext='PPTX', pages=len(pr.slides), text=s)
        if ext in ('.txt', '.md'):
            return dict(ext='TXT', pages=1, text=open(path, encoding='utf-8', errors='ignore').read())
    except Exception as e:
        print(f'  [warn] 解析失败 {ext}：{e}')
    return None


def parse_pics(urls, wid, d):
    paths = []
    for i, u in enumerate(urls):
        p = os.path.join(d, f'{wid}_p{i}{ext_of(u)}')
        if download(u, p):
            paths.append(p)
    return dict(ext='IMG', pages=len(paths), paths=paths, text='') if paths else None


def ffmpeg_bin():
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        for p in ('/opt/homebrew/bin/ffmpeg', '/usr/local/bin/ffmpeg', 'ffmpeg'):
            if os.path.exists(p) or p == 'ffmpeg':
                return p
    return None


def parse_audio(url, path):
    info = dict(ext=ext_of(url).lstrip('.').upper(), pages=0, text='')
    ff = ffmpeg_bin()
    if ff:
        import subprocess
        try:
            out = subprocess.run([ff, '-i', path, '-hide_banner'], capture_output=True, text=True)
            m = re.search(r'Duration: (\d+):(\d+):(\d+\.\d+)', out.stderr)
            if m:
                info['pages'] = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
        except Exception:
            pass
    try:
        from faster_whisper import WhisperModel
        model = WhisperModel(os.environ.get('WHISPER_MODEL', 'base'), compute_type='int8')
        segs, _ = model.transcribe(path, language='zh', vad_filter=True)
        info['text'] = '\n'.join(s.text for s in segs)
    except Exception as e:
        print(f'  [warn] 音频转写不可用（{str(e)[:60]}），可 pip install faster-whisper')
    return info


def parse_video(url, wid, d):
    """关键帧用 ffmpeg 直接从 URL 抽（整片几十上百 MB，不必下载）。"""
    ff = ffmpeg_bin()
    info = dict(ext=ext_of(url).lstrip('.').upper(), pages=0, paths=[], text='')
    if not ff:
        print('  [warn] 未找到 ffmpeg，视频无法抽帧（pip install imageio-ffmpeg）')
        return info
    import subprocess
    try:
        p = subprocess.run([ff, '-i', url, '-hide_banner'], capture_output=True, text=True, timeout=90)
        m = re.search(r'Duration: (\d+):(\d+):(\d+\.\d+)', p.stderr)
        if m:
            dur = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
            info['pages'] = dur
            ts = [max(1, round(dur * f)) for f in (0.15, 0.4, 0.65, 0.9)]
        else:
            ts = [1, 4, 8, 12]
    except Exception as e:
        print(f'  [warn] 视频探测失败：{str(e)[:60]}')
        ts = [1, 4, 8, 12]
    for t in ts:
        p = os.path.join(d, f'{wid}_f{t}.jpg')
        try:
            subprocess.run([ff, '-ss', str(t), '-i', url, '-frames:v', '1', '-update', '1',
                            '-q:v', '4', p, '-y', '-timeout', '40'],
                           capture_output=True, timeout=90)
            if os.path.exists(p):
                info['paths'].append(p)
        except Exception:
            pass
    # 音轨转写（很多 AI 短片无人声，转出来是空也属正常）
    wav = os.path.join(d, f'{wid}_a.wav')
    try:
        subprocess.run([ff, '-ss', '0', '-t', '180', '-i', url, '-vn', '-ac', '1',
                        '-ar', '16000', '-f', 'wav', wav, '-y', '-timeout', '120'],
                       capture_output=True, timeout=180)
        if os.path.exists(wav) and os.path.getsize(wav) > 20000:
            info.update(parse_audio(url, wav))
    except Exception:
        pass
    return info


# ---------------------------------------------------------------- 主流程
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('works', help='fetch_works.py 产出的 works.json')
    ap.add_argument('--dir', default='data/parsed', help='资源与文本落盘目录')
    ap.add_argument('--only', default='', help='只解析指定形态，逗号分隔，如 doc,audio')
    ap.add_argument('--limit', type=int, default=0, help='只解析前 N 件')
    ap.add_argument('--out', default='parsed.json')
    a = ap.parse_args()

    works = json.load(open(a.works, encoding='utf-8'))['works']
    if a.limit:
        works = works[:a.limit]
    only = {x.strip() for x in a.only.split(',') if x.strip()}
    os.makedirs(a.dir, exist_ok=True)
    os.makedirs(os.path.join(a.dir, 'text'), exist_ok=True)

    out = []
    for w in works:
        wid = w['wid']
        u = w['urls']
        kind = w.get('kind_hint') or 'unknown'
        if only and kind not in only:
            continue
        parts = []
        if u['files']:
            for fu in u['files'][:2]:
                if ext_of(fu) in EXT_DOC:
                    fp = os.path.join(a.dir, f'{wid}{ext_of(fu)}')
                    if download(fu, fp):
                        r = parse_doc(fu, fp)
                        if r:
                            parts.append(r)
        if u['pics'] and not parts:
            r = parse_pics(u['pics'], wid, a.dir)
            if r:
                parts.append(r)
        if u['audios']:
            au = u['audios'][0]
            fp = os.path.join(a.dir, f'{wid}{ext_of(au)}')
            if download(au, fp):
                parts.append(parse_audio(au, fp))
        if u['videos']:
            parts.append(parse_video(u['videos'][0], wid, a.dir))

        text = '\n'.join(p.get('text') or '' for p in parts)
        rec = {'wid': wid, 'kind': kind, 'title': w['title'], 'author': w['author'],
               'work_url': w['work_url'], 'parts': parts, 'chars': len(text)}
        if text:
            open(os.path.join(a.dir, 'text', f'{wid}.txt'), 'w', encoding='utf-8').write(text)
            rec['text_file'] = os.path.join(a.dir, 'text', f'{wid}.txt')
        out.append(rec)
        p0 = parts[0] if parts else {}
        print(f"[{wid}] {kind} · {p0.get('ext','-')} · {p0.get('pages','-')}页/段 · "
              f"{len(text)}字 · {w['title'][:26]}")

    json.dump(out, open(a.out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(f'\n解析完成 {len(out)} 件 → {a.out}；全文在 {a.dir}/text/')


if __name__ == '__main__':
    main()
