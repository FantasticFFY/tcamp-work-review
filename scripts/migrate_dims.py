#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
把旧口径（4 维）的 review.json 迁移到新口径（5 维）。

旧：功能完整度35 / 交互体验25 / UI 视觉25 / 创意与主题契合15
新：功能完整度35 / 交互体验25 / 视觉设计15 / 细节质感10 / 创意与主题契合15

原「UI 视觉」按 15:10 拆成「视觉设计」与「细节质感」（四舍五入后微调，保证总分不变）。
这是机械迁移，只为让旧报告能重新生成；要做准，仍建议按新口径重评。

用法：
    migrate_dims.py review.json [--out review_new.json]
不指定 --out 时写到 review_dims5.json。
"""

import argparse
import json
import sys


def migrate_dims(dv):
    """[f, i, ui, c] -> [f, i, v, d, c]"""
    if dv is None or len(dv) != 4:
        return dv
    f, i, ui, c = dv
    v = round(ui * 15 / 25)
    d = ui - v                      # 保证 v + d 与原 ui 一致，总分不变
    d = max(0, min(10, d))
    v = max(0, min(15, v))
    return [f, i, v, d, c]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('review')
    ap.add_argument('--out')
    a = ap.parse_args()

    data = json.load(open(a.review, encoding='utf-8'))
    n = 0
    for sec in data.get('sections', []):
        if sec.get('kind') not in ('web', 'pic'):
            continue
        for w in sec.get('works', []):
            if w.get('dims') and len(w['dims']) == 4:
                w['dims'] = migrate_dims(w['dims'])
                n += 1

    out = a.out or a.review.replace('.json', '_dims5.json')
    json.dump(data, open(out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(f'已迁移 {n} 件 → {out}')
    if n == 0:
        print('提示：没有 4 维数据需要迁移（可能已是新口径）')
    return 0


if __name__ == '__main__':
    sys.exit(main())
