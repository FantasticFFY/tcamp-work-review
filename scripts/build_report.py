#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
步骤 4｜出报告：把 review.json 渲染成可交付的 HTML。

    python3 build_report.py review.json
    python3 build_report.py review.json --works works.json     # 自动补平台链接/后台链接
    python3 build_report.py review.json --out 报告.html

review.json 结构见 assets/review.example.json。必填只有 wid / title / dims，
其余（维度表、视角、总分、链接）会自动补齐。
"""

import argparse
import base64
import io
import json
import os
import sys
from html import escape

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from review_schema import KIND_DIMS, KIND_LABEL, PERSONA, assign_persona, check_review  # noqa: E401


def thumb_b64(path, root='.'):
    from PIL import Image
    p = path if os.path.isabs(path) else os.path.join(root, path)
    im = Image.open(p).convert('RGB')
    im.thumbnail((440, 440))
    buf = io.BytesIO()
    im.save(buf, 'JPEG', quality=72)
    return 'data:image/jpeg;base64,' + base64.b64encode(buf.getvalue()).decode()


def bar(v, mx, color='#185FA5'):
    return f'<div class="bar"><i style="width:{round(v/mx*100)}%;background:{color}"></i></div>'


def dist_html(totals):
    bins = [('<50', 0, 50), ('50–69', 50, 70), ('70–79', 70, 80), ('80–89', 80, 90), ('90+', 90, 101)]
    n = max(len(totals), 1)
    out = []
    for label, lo, hi in bins:
        c = sum(1 for t in totals if lo <= t < hi)
        h = max(4, round(c / n * 100))
        color = '#FF6B2C' if hi == 101 else '#85B7EB'
        out.append(f'<div class="dbin"><div class="dcol" style="height:{h}px;background:{color}"></div>'
                   f'<span class="dn">{c}</span><span class="dl">{label}</span></div>')
    return ''.join(out)


def admin_url(adm):
    """后台任务详情 URL。"""
    if not adm:
        return ''
    if adm.get('camp') and adm.get('task'):
        return f'https://tcampos.qq.com/v2/camps/camp/{adm["camp"]}/task/{adm["task"]}'
    return ''


def build(data, links=None, root='.', locate=None):
    """links: {wid(int|str): 平台作品页 URL}
    locate: {wid: {'kw': 检索词(UID), 'url': 后台任务页 URL}}，用于「复制 UID」按钮"""
    links = links or {}
    locate = locate or {}
    meta = data.get('meta') or {}
    sections = data['sections']
    allw = []

    for sec in sections:
        kind = sec.get('kind') or 'pic'
        sec['kind'] = kind
        sec.setdefault('name', KIND_LABEL.get(kind, kind))
        dims = sec.get('dims') or KIND_DIMS[kind]
        sec['dims'] = [(n, int(m)) for n, m in dims]
        ws = sec.get('works', [])
        for w in ws:
            w['dims'] = w.get('dims')
            w['total'] = sum(w['dims']) if w['dims'] else None
            wu = w.get('work_url') or links.get(str(w['wid'])) or links.get(w['wid']) or ''
            w['work_url'] = wu
            info = locate.get(str(w['wid'])) or locate.get(w['wid']) or {}
            # 检索词优先用 UID（后台搜索框按 UID 可精确命中单条），退回标题
            w['kw'] = info.get('kw') or str(w.get('uid') or w.get('title') or '')
            w['admin_url'] = info.get('url') or admin_url(sec.get('admin'))
        assign_persona(ws)
        allw += ws

    # ---------- 复制 UID 按钮 ----------
    def locate_btn(w):
        """只做一件事：把该作品的 UID 复制到剪贴板。
        后台检索接口 Filter.Keyword 支持按 UID 精确命中单条，所以复制 UID 比抄标题更准。
        不做自动搜索：跨域限制，本地报告无法操作 tcampos 页面的输入框。"""
        kw = (w.get('kw') or '').strip()
        if not kw:
            return ''
        return (f'<button class="locate" data-kw="{escape(kw)}" '
                f'title="复制该作品 UID，到后台任务页检索框粘贴即可定位到这条记录">'
                f'复制 UID</button>')

    # ---------- 甄选清单 ----------
    sel_rows = ''
    order = {'建议甄选': 0, '候选': 1}
    picked = sorted([w for w in allw if w.get('rec') or w.get('comment')],
                    key=lambda x: (order.get(x.get('rec'), 9), -(x['total'] or -1)))
    for w in picked:
        tag = w.get('rec') or '候选'
        checked = 'checked' if tag == '建议甄选' else ''
        btn = (f'<button class="copy" data-t="c{w["wid"]}">复制点评</button>' if w.get('comment') else '')
        ta = (f'<textarea class="hide" id="c{w["wid"]}">{escape(w["comment"])}</textarea>'
              if w.get('comment') else '')
        jump = f'<button class="jump" data-w="w{w["wid"]}">查看分析 ↓</button>'
        wk = f'<a href="{w["work_url"]}" target="_blank">作品页</a>' if w['work_url'] else ''
        loc = locate_btn(w)
        sel_rows += (f'<div class="sel-row"><input type="checkbox" {checked}>'
                     f'<b class="stag">{tag}</b><span class="sname">{escape(w["title"])}</span>'
                     f'<span class="sscore">{w["total"]} 分</span>{jump}{wk}{loc}{btn}{ta}</div>')

    # ---------- 卡片 ----------
    def card(w, sec):
        dims = sec['dims']
        if w['dims']:
            dim_rows = ''.join(f'<div class="dim"><span class="dname">{n}</span>{bar(v, m)}'
                               f'<span class="dval">{v}<em>/{m}</em></span></div>'
                               for (n, m), v in zip(dims, w['dims']))
            score_html = f'<span class="score">{w["total"]}<em>分</em></span>'
        else:
            dim_rows = '<div class="nodata">证据不足，暂不评分</div>'
            score_html = '<span class="score pending">待评</span>'

        pv_html = ''
        if w.get('persona'):
            fg, bg = PERSONA[w['persona']]
            pv_html = f'<span class="pview" style="background:{bg};color:{fg}">{w["persona"]}视角</span>'
        if w.get('comment'):
            comment_html = (f'<div class="cmt"><div class="cmt-head">'
                            f'<span class="cmt-tag">平台点评（{len(w["comment"])} 字）</span>{pv_html}'
                            f'<button class="copy" data-t="c{w["wid"]}">复制点评</button></div>'
                            f'{escape(w["comment"])}</div>')
        else:
            comment_html = f'<div class="short">{escape(w.get("short") or "（点评待生成）")}</div>'
        rec = ''
        if w.get('rec'):
            color = '#FF6B2C' if w['rec'] == '建议甄选' else '#854F0B'
            rec = (f'<div class="rec" style="border-color:{color};color:{color}"><b>{w["rec"]}</b>'
                   f'{escape(w.get("rec_note") or "")}</div>')

        # 媒体区
        k = sec['kind']
        thumb = w.get('thumb') or (w.get('frames') or [None])[0]
        tname = w.get('tier') or k.upper()
        if thumb and k in ('web', 'pic', 'video', 'agent'):
            try:
                media = (f'<div class="thumbwrap"><img src="{thumb_b64(thumb, root)}" alt="">'
                         f'<span class="tier">{escape(tname)}评审</span></div>')
            except Exception as e:
                media = f'<div class="docwrap"><div class="doctype">{k}</div><div class="docex">{e}</div></div>'
        elif k == 'doc':
            d = w.get('doc') or {}
            media = (f'<div class="docwrap"><div class="doctype">{escape(d.get("ext", "文档"))}</div>'
                     f'<div class="docmeta">{d.get("pages", "-")} 页 · {d.get("chars", 0):,} 字</div>'
                     f'<div class="docex">{escape((d.get("excerpt") or "")[:78])}…</div>'
                     f'<span class="tier">{escape(tname)}评审</span></div>')
        elif k == 'audio' and (w.get('audio') or {}):
            a = w['audio']
            media = (f'<div class="docwrap audiowrap"><div class="doctype">♪ 音频</div>'
                     f'<div class="docmeta">{a.get("dur", "-")} · 转写 {a.get("chars", 0):,} 字</div>'
                     f'<div class="docex">{escape((a.get("excerpt") or "")[:78])}…</div>'
                     f'<span class="tier">音频评审</span></div>')
        else:
            # 无预览图（截图类作品未附缩略图）→ 通用占位，不要落到音频样式
            media = (f'<div class="docwrap"><div class="doctype">{escape(KIND_LABEL.get(k, k))}</div>'
                     f'<div class="docmeta">{escape(tname)} 档 · 无预览图</div>'
                     f'<div class="docex">{escape((w.get("short") or w.get("title") or "")[:60])}</div>'
                     f'<span class="tier">{escape(tname)}评审</span></div>')

        link_html = f'<a href="{w["work_url"]}" target="_blank">平台作品页</a>' if w['work_url'] else ''
        if w.get('raw_url'):
            link_html += f'<a href="{w["raw_url"]}" target="_blank">学生提交链接</a>'
        link_html += locate_btn(w)
        metas = [w.get('author') or '', w.get('wtype') or '', f'{w.get("evidence") or ""}',
                 f'置信度 {w.get("conf") or "-"}' if w.get('conf') else '']
        metaline = ' · '.join(m for m in metas if m)
        return f'''<div class="card" id="w{w['wid']}">
  {media}
  <div class="body">
    <div class="head"><span class="title">{escape(w['title'])}</span>{score_html}</div>
    <div class="meta">{escape(metaline)}</div>
    <div class="links">{link_html}</div>
    <div class="dims">{dim_rows}</div>
    {comment_html}{rec}
  </div>
</div>'''

    # ---------- 分节 ----------
    sec_blocks = ''
    for sec in sections:
        ws = sorted(sec['works'], key=lambda x: -(x['total'] or -1))
        adm = sec.get('admin') or {}
        admin_html = ''
        if adm.get('camp') and adm.get('task'):
            admin_html = (f'<a class="camp-admin" href="https://tcampos.qq.com/v2/camps/camp/'
                          f'{adm["camp"]}/task/{adm["task"]}" target="_blank" '
                          f'title="在 tcampos 管理后台打开该作品上传任务">后台任务详情 ↗</a>')
        cs = [w['total'] for w in ws if w['total']]
        avg = round(sum(cs) / len(cs), 1) if cs else '-'
        dimnote = ' / '.join(f'{n} {m}' for n, m in sec['dims'])
        note = escape(sec.get('note') or '')
        sec_blocks += f'''<div class="kindsec">
  <div class="khead"><div>
    <div class="kname">{escape(sec['name'])} <span class="kcount">{len(ws)} 件</span>{admin_html}</div>
    <div class="kmeta">{escape(sec.get('meta') or '')} · 均分 {avg}</div>
    <div class="knote">{note}<br>维度表：{dimnote}</div>
  </div></div>
  {''.join(card(w, sec) for w in ws)}</div>'''

    scored = [w['total'] for w in allw if w['total']]
    avg = round(sum(scored) / len(scored), 1) if scored else '-'
    sel = [w for w in allw if w.get('rec') == '建议甄选']
    cand = [w for w in allw if w.get('rec') == '候选']
    pend = [w for w in allw if not w['total']]

    foot = escape(meta.get('foot') or '')
    html = f'''<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(meta.get('title') or '作品甄选评审报告')}</title>
<style>
*{{margin:0;padding:0;box-sizing:border-box}}
body{{font-family:-apple-system,"PingFang SC","Helvetica Neue",sans-serif;background:#F5F5F7;color:#1d1d1f;padding:28px 20px 60px}}
.wrap{{max-width:1080px;margin:0 auto}}
h1{{font-size:22px;font-weight:600}}
.sub{{color:#6e6e73;font-size:13px;margin-top:6px;line-height:1.7}}
.note{{background:#FFF1E9;border:1px solid #FFD9C2;border-radius:10px;padding:10px 14px;font-size:12px;color:#993C1D;margin-top:14px;line-height:1.8}}
.stats{{display:flex;gap:12px;margin:18px 0 8px;flex-wrap:wrap}}
.stat{{background:#fff;border-radius:12px;padding:14px 18px;min-width:120px;flex:1}}
.stat b{{font-size:24px;font-weight:600}}
.stat span{{display:block;color:#6e6e73;font-size:12px;margin-top:2px}}
.dist{{background:#fff;border-radius:12px;padding:16px 18px;display:flex;align-items:flex-end;gap:16px;margin:12px 0 24px}}
.dist .dt{{font-size:13px;color:#6e6e73;align-self:center;white-space:nowrap}}
.dbin{{display:flex;flex-direction:column;align-items:center;gap:3px}}
.dcol{{width:40px;border-radius:4px 4px 0 0}}
.dn{{font-size:12px;font-weight:600}}
.dl{{font-size:11px;color:#6e6e73}}
.kindsec{{margin-top:30px}}
.khead{{margin-bottom:12px}}
.kname{{font-size:17px;font-weight:600}}
.camp-admin{{display:inline-block;margin-left:10px;font-size:12px;font-weight:400;color:#0052D9;
  text-decoration:none;padding:2px 10px;border:1px solid #C7D9F5;border-radius:20px;background:#F0F5FF;vertical-align:3px}}
.camp-admin:hover{{background:#0052D9;color:#fff;border-color:#0052D9}}
.kcount{{font-size:12px;font-weight:500;color:#FF6B2C;background:#FFF1E9;border-radius:20px;padding:2px 10px;margin-left:8px;vertical-align:2px}}
.kmeta{{font-size:12px;color:#6e6e73;margin-top:3px}}
.knote{{font-size:12px;color:#854F0B;background:#FAEEDA;border-radius:8px;padding:7px 12px;margin-top:8px;line-height:1.7}}
.card{{background:#fff;border-radius:12px;padding:16px;display:flex;gap:16px;margin-bottom:12px;scroll-margin-top:18px}}
.card.flash{{animation:flash 2.2s ease-out}}
@keyframes flash{{
  0%,55%{{box-shadow:0 0 0 3px rgba(255,107,44,.5);background:#FFF8F3}}
  100%{{box-shadow:0 0 0 3px rgba(255,107,44,0);background:#fff}}
}}
.thumbwrap{{position:relative;flex:0 0 168px}}
.thumbwrap img{{width:168px;height:126px;object-fit:cover;border-radius:8px;border:1px solid #ececee}}
.tier{{position:absolute;top:6px;left:6px;font-size:11px;padding:2px 8px;border-radius:20px;font-weight:500;background:#185FA5;color:#E6F1FB}}
.docwrap{{position:relative;flex:0 0 168px;height:126px;background:#F7F8FA;border:1px solid #E8E8ED;border-radius:8px;padding:12px;overflow:hidden}}
.audiowrap{{background:linear-gradient(135deg,#F3EEFE,#EEF7FD)}}
.doctype{{font-size:14px;font-weight:600;color:#185FA5}}
.docmeta{{font-size:11px;color:#6e6e73;margin-top:3px}}
.docex{{font-size:11px;color:#494949;margin-top:9px;line-height:1.55}}
.body{{flex:1;min-width:0}}
.head{{display:flex;justify-content:space-between;align-items:baseline;gap:10px}}
.title{{font-size:15px;font-weight:600}}
.score{{font-size:24px;font-weight:600;color:#185FA5}}
.score em{{font-style:normal;font-size:12px;color:#6e6e73;margin-left:2px}}
.score.pending{{font-size:16px;color:#9a9aa0}}
.meta{{font-size:12px;color:#6e6e73;margin:4px 0 8px}}
.links{{display:flex;gap:12px;flex-wrap:wrap;margin:0 0 9px}}
.links a{{font-size:12px;color:#185FA5;text-decoration:none;border-bottom:1px solid #B5D4F4}}
.links a:hover{{color:#FF6B2C;border-color:#FF6B2C}}
.dims{{display:grid;grid-template-columns:1fr 1fr;gap:5px 22px}}
.dim{{display:flex;align-items:center;gap:8px}}
.dname{{font-size:12px;color:#494949;width:104px;flex:none}}
.bar{{flex:1;height:5px;background:#ECECEE;border-radius:3px;overflow:hidden}}
.bar i{{display:block;height:100%;border-radius:3px}}
.dval{{font-size:12px;font-weight:600;width:38px;text-align:right;flex:none}}
.dval em{{font-style:normal;color:#9a9aa0;font-weight:400}}
.nodata{{font-size:12px;color:#9a9aa0;padding:6px 0}}
.cmt{{font-size:13px;line-height:1.8;color:#333;background:#F7F7F8;border-left:3px solid #FF6B2C;border-radius:0 8px 8px 0;padding:10px 14px;margin-top:10px}}
.cmt-tag{{font-size:11px;color:#FF6B2C;font-weight:600}}
.pview{{font-size:11px;padding:2px 8px;border-radius:20px;font-weight:500;margin-right:auto}}
.cmt-head{{display:flex;justify-content:space-between;align-items:center;margin-bottom:5px}}
.short{{font-size:13px;color:#494949;background:#F7F7F8;border-radius:8px;padding:9px 14px;margin-top:10px;line-height:1.7}}
.rec{{font-size:13px;border:1px dashed;border-radius:8px;padding:8px 14px;margin-top:10px}}
.rec b{{margin-right:10px}}
.selbox{{background:#fff;border-radius:12px;padding:14px 18px;margin:12px 0 4px;border:1px solid #ececee}}
.seltitle{{font-size:14px;font-weight:600;margin-bottom:8px}}
.seltitle span{{font-weight:400;font-size:12px;color:#6e6e73;margin-left:6px}}
.sel-row{{display:flex;align-items:center;gap:10px;font-size:13px;padding:7px 0;border-top:1px solid #f2f2f4;flex-wrap:wrap}}
.stag{{font-size:11px;padding:2px 8px;border-radius:20px;background:#FFF1E9;color:#FF6B2C}}
.sname{{font-weight:500}}
.sscore{{color:#185FA5;font-weight:600}}
.sel-row a{{font-size:12px;color:#185FA5;text-decoration:none;border-bottom:1px solid #B5D4F4}}
input[type=checkbox]{{transform:scale(1.2);accent-color:#FF6B2C;margin-right:6px}}
.copy{{font-size:11px;padding:3px 11px;border:1px solid #FF6B2C;color:#FF6B2C;background:#fff;border-radius:20px;cursor:pointer;font-family:inherit}}
.copy:hover{{background:#FF6B2C;color:#fff}}
.copy.done{{background:#0F6E56;border-color:#0F6E56;color:#fff}}
.jump{{font-size:11px;padding:3px 11px;border:1px solid #d2d2d7;color:#185FA5;background:#fff;border-radius:20px;cursor:pointer;font-family:inherit}}
.jump:hover{{background:#185FA5;color:#fff;border-color:#185FA5}}
.locate{{font-size:11px;padding:3px 11px;border:1px solid #0052D9;color:#0052D9;background:#fff;border-radius:20px;cursor:pointer;font-family:inherit}}
.locate:hover{{background:#0052D9;color:#fff}}
.locate.done{{background:#0F6E56;border-color:#0F6E56;color:#fff}}
.loc-tip{{font-size:11px;color:#0F6E56;background:#E1F5EE;border-radius:20px;padding:3px 10px;margin-left:6px}}
.links a,.links .locate{{margin-right:8px}}
#backtop{{position:fixed;right:22px;bottom:22px;font-size:12px;padding:9px 16px;border:1px solid #d2d2d7;background:#fff;color:#1d1d1f;border-radius:22px;cursor:pointer;font-family:inherit;box-shadow:0 4px 14px rgba(0,0,0,.12);opacity:0;pointer-events:none;transition:opacity .2s}}
#backtop.show{{opacity:1;pointer-events:auto}}
#backtop:hover{{border-color:#FF6B2C;color:#FF6B2C}}
.hide{{display:none}}
.foot{{margin-top:30px;background:#fff;border-radius:12px;padding:18px 20px;font-size:12px;color:#6e6e73;line-height:2}}
.foot b{{color:#1d1d1f}}
</style></head><body><div class="wrap">
<h1>{escape(meta.get('title') or '作品甄选评审报告')}</h1>
<div class="sub">{escape(meta.get('subtitle') or '')}</div>
<div class="note">{escape(meta.get('note') or '')}</div>

<div class="stats">
<div class="stat"><b>{len(allw)}</b><span>作品件数</span></div>
<div class="stat"><b>{avg}</b><span>总均分（{len(scored)} 件已评）</span></div>
<div class="stat"><b>{len(sel)}</b><span>建议甄选</span></div>
<div class="stat"><b>{len(cand)}</b><span>候选待复核</span></div>
<div class="stat"><b>{len(pend)}</b><span>证据待补</span></div>
</div>
<div class="dist"><span class="dt">分数分布</span>{dist_html(scored)}</div>

<div class="selbox">
<div class="seltitle">甄选操作清单 <span>（勾选后按作品页链接到后台设甄选，点评可一键复制；
「复制 UID」= 复制该作品 UID，到后台任务页检索框 ⌘V/⌃V 粘贴即可定位到这条记录。
任务页入口在各分节头部）</span></div>
{sel_rows}
</div>

{sec_blocks}

<div class="foot">{foot}</div>
</div>
<button id="backtop">↑ 返回甄选清单</button>
<script>
function copyText(txt, cb){{
  var ta = document.createElement('textarea');
  ta.value = txt; ta.style.position = 'fixed'; ta.style.opacity = '0';
  document.body.appendChild(ta); ta.select();
  var ok = false;
  try {{ ok = document.execCommand('copy'); }} catch(e) {{}}
  document.body.removeChild(ta);
  if (!ok && navigator.clipboard) {{ navigator.clipboard.writeText(txt).then(cb, cb); return; }}
  cb();
}}
document.querySelectorAll('.locate').forEach(function(b){{
  b.addEventListener('click', function(){{
    var old = b.textContent;
    copyText(b.dataset.kw, function(){{
      b.textContent = '已复制 ✓';
      b.classList.add('done');
      var tip = document.createElement('span');
      tip.className = 'loc-tip';
      tip.textContent = '已复制 UID ' + b.dataset.kw + ' → 后台检索框 ⌘V/⌃V 粘贴即可定位';
      b.parentNode.insertBefore(tip, b.nextSibling);
      setTimeout(function(){{ if (tip.parentNode) tip.parentNode.removeChild(tip); }}, 6000);
      setTimeout(function(){{ b.textContent = old; b.classList.remove('done'); }}, 2600);
    }});
  }});
}});
document.querySelectorAll('.copy').forEach(function(b){{
  b.addEventListener('click', function(){{
    var t = document.getElementById(b.dataset.t);
    var txt = t ? t.value : '';
    var old = b.textContent;
    var done = function(){{
      b.textContent = '已复制 ✓';
      b.classList.add('done');
      setTimeout(function(){{ b.textContent = old; b.classList.remove('done'); }}, 1600);
    }};
    var fallback = function(){{
      t.style.display = 'block';
      t.select();
      try {{ document.execCommand('copy'); }} catch(e) {{}}
      t.style.display = 'none';
      done();
    }};
    if (navigator.clipboard && window.isSecureContext) {{
      navigator.clipboard.writeText(txt).then(done).catch(fallback);
    }} else {{
      fallback();
    }}
  }});
}});
var lastFlash = null;
document.querySelectorAll('.jump').forEach(function(b){{
  b.addEventListener('click', function(){{
    var el = document.getElementById(b.dataset.w);
    if (!el) return;
    if (lastFlash) lastFlash.classList.remove('flash');
    el.scrollIntoView({{behavior:'smooth', block:'center'}});
    void el.offsetWidth;
    el.classList.add('flash');
    lastFlash = el;
    setTimeout(function(){{ el.classList.remove('flash'); }}, 2400);
  }});
}});
var bt = document.getElementById('backtop');
var selbox = document.querySelector('.selbox');
bt.addEventListener('click', function(){{
  if (selbox) selbox.scrollIntoView({{behavior:'smooth', block:'start'}});
  if (lastFlash) {{ lastFlash.classList.remove('flash'); lastFlash = null; }}
}});
window.addEventListener('scroll', function(){{
  bt.classList.toggle('show', window.scrollY > 320);
}});
</script>
</body></html>'''
    return html


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('review', help='review.json')
    ap.add_argument('--works', help='works.json，用于自动补平台作品页链接')
    ap.add_argument('--out', default='作品甄选评审报告.html')
    ap.add_argument('--root', default='.', help='缩略图相对路径的根目录')
    ap.add_argument('--strict', action='store_true', help='自检不通过时不生成报告')
    a = ap.parse_args()

    data = json.load(open(a.review, encoding='utf-8'))
    links = {}
    locate = {}
    if a.works:
        wd = json.load(open(a.works, encoding='utf-8'))
        adm = {'camp': wd['camp']['id'], 'task': wd['task']['id']}
        url = admin_url(adm)
        for w in wd.get('works', []):
            if w.get('work_url'):
                links[w['wid']] = w['work_url']
            links[str(w['wid'])] = w.get('work_url') or ''
            # 后台检索框支持按 UID 精确命中，优先用 UID；没有就退回标题
            locate[str(w['wid'])] = {'kw': w.get('uid') or w.get('title') or '', 'url': url}
        # 未指定 admin 的分节，用 works.json 里的班级/任务补上
        for sec in data['sections']:
            sec.setdefault('admin', adm)

    issues = check_review(data['sections'])
    if issues:
        print('\n!! 质量自检发现问题：')
        for i in issues:
            print('  -', i)
        if a.strict:
            print('\n--strict：未生成报告，请改完 review.json 再跑')
            sys.exit(1)
    else:
        print('质量自检：通过（字数 / 禁用词 / 结尾雷同 / 维度满分）')

    html = build(data, links, root=a.root, locate=locate)
    open(a.out, 'w', encoding='utf-8').write(html)
    print(f'OK {a.out} {os.path.getsize(a.out)//1024} KB')
    for sec in data['sections']:
        print(f"  {sec['name']}: " + ' / '.join(
            f"{w['wid']}={w['total']}" for w in sorted(sec['works'], key=lambda x: -(x['total'] or -1))))


if __name__ == '__main__':
    main()
