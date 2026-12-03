#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
人工标记反查（seed check）。

运营常会先在管理后台把顺眼的作品设为「主站可见」（Scope=1）或甄选
（IsSelected=true）。这些人工种子是强信号：运营亲眼看过、觉得可以。
如果它们在自动评审里分数反而低（< 候选线），几乎一定是自动化低估
（登录墙 / 权限页 / 截图证据没用上），必须进重评队列，而不是放着。

用法：
  python3 seed_check.py works.json review.json [--line 80]
输出：种子作品的 wid / 人工标记类型 / 评分 / 处置建议，退出码 0；
有「人工选中但低分」时额外打印 RESEED 队列。

works.json 需含 is_selected / scope 字段（fetch_works.py 已带）。
"""
import argparse
import json
import sys


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('works')
    ap.add_argument('review')
    ap.add_argument('--line', type=int, default=80, help='候选线，种子低于此分进 RESEED')
    a = ap.parse_args()

    W = {w['wid']: w for w in json.load(open(a.works, encoding='utf-8'))['works']}
    rev = json.load(open(a.review, encoding='utf-8'))
    R = {}
    for sec in rev.get('sections', []):
        for w in sec.get('works', []):
            R[w['wid']] = w

    seeds = []
    for wid, w in W.items():
        marks = []
        if w.get('is_selected'):
            marks.append('平台甄选')
        if w.get('scope') == 1:
            marks.append('主站可见')
        if not marks:
            continue
        r = R.get(wid, {})
        dims = r.get('dims')
        score = sum(dims) if dims else None
        seeds.append({'wid': wid, 'title': w.get('title', ''), 'author': w.get('author', ''),
                      'marks': marks, 'score': score,
                      'evidence': r.get('evidence') or '', 'comment': bool((r.get('comment') or '').strip())})

    if not seeds:
        print('平台无人工标记作品（Scope=1 / IsSelected），无需反查。')
        return

    print(f'平台人工标记 {len(seeds)} 件：')
    reseed = []
    for s in sorted(seeds, key=lambda x: (x['score'] is None, x['score'] or 0)):
        line = f"  {s['wid']} {'/'.join(s['marks'])} | {s['title'][:26]} | {s['author']} | 评分={s['score']}"
        if s['score'] is not None and s['score'] < a.line:
            line += f'  ← RESEED（人工选中但低于候选线 {a.line}，疑似低估）'
            reseed.append(s)
        print(line)

    if reseed:
        print(f'\nRESEED 队列 {len(reseed)} 件：对这批作品做增强登录 + 全量学生截图（B 档）后重评，')
        print('并把结果与人工种子对照汇报给运营。')
        json.dump(reseed, open('reseed_queue.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        print("已写出 reseed_queue.json")
    else:
        print(f'\n全部种子 ≥ {a.line} 分，无低估嫌疑。')


if __name__ == '__main__':
    main()
