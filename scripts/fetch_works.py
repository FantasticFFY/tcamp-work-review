#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
步骤 1｜取数：班级 → 作品上传任务 → 已完成作品，落盘 works.json。

用法：
    python3 fetch_works.py --slug Zk8yvrXi                  # 按 slug 找班
    python3 fetch_works.py --camp 11634 --limit 5           # 抽样 5 件
    python3 fetch_works.py --camp 11634 --task 8667 --all   # 全量拉取
    python3 fetch_works.py --slug Zk8yvrXi --out out.json

输出 works.json 结构见 assets/works.example.json。
"""

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tcampos_client import Client, list_camp, list_camp_task, list_user_task_record  # noqa: E402

MEDIA_KEYS = {'Pics': 'pics', 'Files': 'files', 'Videos': 'videos',
              'Apps': 'apps', 'Audios': 'audios', 'ThreedWorks': 'threed'}
EXT_DOC = ('.pdf', '.docx', '.pptx', '.doc', '.ppt', '.txt', '.md')
EXT_AUD = ('.mp3', '.wav', '.m4a', '.aac', '.ogg', '.flac')
EXT_VID = ('.mp4', '.mov', '.avi', '.mkv', '.webm')


def pick_task(tasks, want=None):
    """选作品上传任务：指定了就用，否则挑 Type=creation 且完成数最多的。"""
    if want:
        for t in tasks:
            if t.get('ID') == want:
                return t
        raise SystemExit(f'班级下没有任务 {want}')
    cands = [t for t in tasks if (t.get('Type') or '').lower() == 'creation']
    if not cands:
        raise SystemExit('该班级没有 creation（作品上传）类型的任务')
    cands.sort(key=lambda t: (t.get('Progress') or {}).get('Done') or 0, reverse=True)
    return cands[0]


def ext_of(url):
    p = url.split('?')[0].lower()
    for ext in EXT_DOC + EXT_AUD + EXT_VID + ('.png', '.jpg', '.jpeg', '.gif', '.webp'):
        if p.endswith(ext):
            return ext
    return ''


def parse_entry(e):
    cr = e.get('Creation') or {}
    if not cr:
        return None
    content = cr.get('Content') or {}
    urls = {}
    for k, name in MEDIA_KEYS.items():
        urls[name] = [it.get('URL') or it.get('Url') or '' for it in (content.get(k) or [])]
        urls[name] = [u for u in urls[name] if u]
    work_url = (cr.get('WorkURL') or cr.get('WorkUrl') or cr.get('Url')
                or cr.get('ShareURL') or '')
    author = cr.get('Author') or e.get('UserName') or (e.get('User') or {}).get('Nickname') or ''
    return {
        'wid': cr.get('ID'),
        'uid': str(e.get('Uid') or ''),   # 后台检索框支持按 UID 精确命中，用于报告「复制 UID」按钮
        'title': cr.get('Title') or '',
        'desc': cr.get('Desc') or '',
        'author': author,
        'work_url': work_url,
        'is_selected': cr.get('IsSelected'),
        'scope': cr.get('Scope'),          # 1=主站可见（运营手工标记），3=默认
        'sel_comment': (cr.get('SelectComment') or '').strip(),
        'urls': urls,
        'npic': len(urls['pics']),
        'nfile': len(urls['files']),
        'nvdo': len(urls['videos']),
        'napp': len(urls['apps']),
        'naud': len(urls['audios']),
    }


def guess_kind(urls):
    """按资源构成猜作品形态，供 parse_works 与评分选维度表参考。"""
    npic = len(urls['pics'])
    nfile = len(urls['files'])
    nvdo = len(urls['videos'])
    napp = len(urls['apps'])
    naud = len(urls['audios'])
    if naud and not nfile and not nvdo and npic <= 1:
        return 'audio'
    if nvdo:
        return 'video'
    if nfile:
        exts = [ext_of(x) for x in urls['files']]
        if any(x in EXT_DOC for x in exts):
            return 'doc'
        if any(x in EXT_AUD for x in exts):
            return 'audio'
        if any(x in EXT_VID for x in exts):
            return 'video'
    if npic:
        return 'pic'
    if napp:
        return 'web'
    return 'unknown'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--camp', type=int, help='班级 ID')
    ap.add_argument('--slug', help='班级 slug（如 Zk8yvrXi）')
    ap.add_argument('--name', help='班级名称关键词')
    ap.add_argument('--task', type=int, help='指定作品上传任务 ID')
    ap.add_argument('--limit', type=int, default=5, help='抽样件数，默认 5')
    ap.add_argument('--all', action='store_true', help='拉取全部已完成作品')
    ap.add_argument('--out', default='works.json', help='输出文件')
    a = ap.parse_args()

    c = Client()

    # 1) 定班级
    camp_id, camp_name, slug = a.camp, '', a.slug or ''
    if not camp_id:
        if not (slug or a.name):
            raise SystemExit('需要 --camp 或 --slug 或 --name')
        camps = list_camp(c, name=a.name, slug=slug, page_size=200)
        if slug:
            exact = [x for x in camps if (x.get('Slug') or '').lower() == slug.lower()]
            if exact:
                camps = exact
        if not camps:
            raise SystemExit(f'没找到班级：{slug or a.name}')
        camp_id = camps[0].get('ID')
        camp_name = camps[0].get('Name') or ''
        slug = camps[0].get('Slug') or slug
    else:
        r = list_camp(c) or []
        hit = [x for x in r if x.get('ID') == camp_id]
        if hit:
            camp_name = hit[0].get('Name') or ''

    # 2) 定任务
    tasks = list_camp_task(c, camp_id)
    task = pick_task(tasks, a.task)
    tid = task.get('ID')
    prog = task.get('Progress') or {}
    print(f'班级 {camp_id} {camp_name}')
    print(f'任务 {tid}「{task.get("Name")}」已完成 {prog.get("Done", 0)}/{prog.get("Total", 0)}')

    # 3) 拉作品
    want = (prog.get('Done') or 0) if a.all else a.limit
    works, page = [], 1
    while len(works) < max(want, 1):
        size = min(50, max(want - len(works), 1))
        res = list_user_task_record(c, tid, page_size=size, page_num=page)
        ents = (res.get('Entries') or [])
        if not ents:
            break
        for e in ents:
            w = parse_entry(e)
            if w and w['wid']:
                w['kind_hint'] = guess_kind(w['urls'])
                works.append(w)
        total = res.get('Total') or 0
        if len(works) >= total or not a.all:
            break
        page += 1
    works = works[:want] if not a.all else works

    out = {
        'camp': {'id': camp_id, 'name': camp_name, 'slug': slug,
                 'admin_url': f'https://tcampos.qq.com/v2/camps/camp/{camp_id}'},
        'task': {'id': tid, 'name': task.get('Name'),
                 'done': prog.get('Done', 0), 'total': prog.get('Total', 0),
                 'admin_url': f'https://tcampos.qq.com/v2/camps/camp/{camp_id}/task/{tid}'},
        'count': len(works),
        'works': works,
    }
    json.dump(out, open(a.out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

    # 4) 形态摘要，帮判断下一步怎么解析
    import collections
    kinds = collections.Counter(w['kind_hint'] for w in works)
    print(f'已取 {len(works)} 件 → {a.out}')
    print('形态分布：' + ' / '.join(f'{k} {v}' for k, v in kinds.most_common()))
    for w in works[:10]:
        print(f"  {w['wid']} [{w['kind_hint']}] {w['title'][:28]} · {w['author'][:8]}")


if __name__ == '__main__':
    main()
