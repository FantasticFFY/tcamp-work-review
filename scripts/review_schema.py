#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
评分与点评的口径定义（v1.0）。
v1.0 变更：① 网页 / 小程序的「UI 视觉 25」拆为「视觉设计 15 + 细节质感 10」；
② 点评新增「总评起手」自检——首句落在材料名词上会被点名，要求判断起手。

这个文件是「评分口径」的唯一事实来源：
- build_report.py 用它选维度表、分配点评视角、做质量自检
- references/rubric.md 是给人和 LLM 读的同款说明，两者要同步改

修改口径请改这里，不要在各报告脚本里硬编码。
"""

import re

# ---------------------------------------------------------------- 维度表
# 每类作品一套。键 = 作品形态 kind，值 = [(维度名, 满分), ...]，合计 100。
# 网页 / 小程序：UI 拆成「视觉设计 15 + 细节质感 10」两项打，
# 避免原来一个「UI 视觉 25」把配色排版和空状态动效混在一起、拉开不了差距。
KIND_DIMS = {
    'web':    [('功能完整度', 35), ('交互体验', 25), ('视觉设计', 15), ('细节质感', 10), ('创意与主题契合', 15)],
    'pic':    [('功能完整度', 35), ('交互体验', 25), ('视觉设计', 15), ('细节质感', 10), ('创意与主题契合', 15)],
    'doc':    [('内容深度', 35), ('结构逻辑', 25), ('论证与证据', 25), ('呈现与表达', 15)],
    'audio':  [('内容与观点', 35), ('结构组织', 25), ('表达感染力', 25), ('完成度', 15)],
    'video':  [('叙事与立意', 30), ('画面视觉', 30), ('声音设计', 20), ('完成度节奏', 20)],
    'agent':  [('提示词与角色', 25), ('对话质量', 35), ('场景价值', 25), ('完成度', 15)],
}

# kind 的默认中文名，用于报告分节标题
KIND_LABEL = {
    'web': '网页应用', 'pic': '图片 / 截图作品', 'doc': '文档 / 报告 / PPT',
    'audio': '音频播客', 'video': '视频短片', 'agent': '智能体 / Agent',
}

# ---------------------------------------------------------------- 证据分档
# 评什么维度，取决于手上有什么证据；证据不足时给低置信度，不硬评。
EVIDENCE_TIERS = {
    'A': {'name': '可运行评审', 'desc': '外链可打开且内容与作品相符，能看功能与交互',
          'conf': '高', 'can_select': True},
    'B': {'name': '材料评审', 'desc': '多张截图 / 视频 / 可提取正文的文档，能看主要流程',
          'conf': '高', 'can_select': True},
    'C': {'name': '有限材料', 'desc': '仅单张图 / 单份短文，只能评完成度与主题契合',
          'conf': '中', 'can_select': False},
    'D': {'name': '证据不足', 'desc': '链接不可达且无材料，或内容与标题明显不符',
          'conf': '低', 'can_select': False},
}

# ---------------------------------------------------------------- 点评视角库
# 模拟不同导师：关注侧重、用词习惯、收尾句式各不相同，避免同一展示位同质化。
# 值 = (文字色, 底色)
PERSONA = {
    '命题价值': ('#0F6E56', '#E1F5EE'),
    '工程实现': ('#185FA5', '#E6F1FB'),
    '用户体验': ('#993C1D', '#FFF1E9'),
    '视觉设计': ('#854F0B', '#FAEEDA'),
    '产品逻辑': ('#5B4FA8', '#EDEAFA'),
    '数据与智能': ('#0E7490', '#E0F2F7'),
    '叙事表达': ('#A33A6B', '#FBEAF1'),
    '创意趣味': ('#7C3AED', '#F1EBFE'),
}

# 按作品类型给出视角候选（顺序即优先级）
TYPE_PERSONA = {
    '系统': ['工程实现', '产品逻辑', '命题价值', '用户体验'],
    '工具': ['用户体验', '产品逻辑', '视觉设计', '命题价值'],
    '游戏': ['创意趣味', '视觉设计', '用户体验', '产品逻辑'],
    'AI':   ['数据与智能', '产品逻辑', '用户体验', '命题价值'],
    '文创': ['叙事表达', '视觉设计', '命题价值', '用户体验'],
    '研究': ['数据与智能', '命题价值', '叙事表达', '视觉设计'],
    '文档': ['叙事表达', '视觉设计', '命题价值', '产品逻辑'],
}

# 视角分配：按类型取候选，避开同节最近 2 件已用视角
def assign_persona(works, window=2):
    """works: [dict]，就地写入 persona 并返回。已指定的保留不动。"""
    recent = []
    for w in works:
        p = w.get('persona')
        if not p:
            cands = TYPE_PERSONA.get(w.get('wtype') or '工具', TYPE_PERSONA['工具'])
            p = next((c for c in cands if c not in recent[-window:]), cands[0])
            w['persona'] = p
        recent.append(p)
    return works

# ---------------------------------------------------------------- 质量自检
# 平台点评会公开展示，不能暴露评审依据，也不能写成模板。
BAN_WORDS = ['截图', '快照', '从图上看', '从截图看', '提交的材料', '素材', '据图', '图中',
             '从文档看', '从转写看', '识别结果']

# 禁用话术：评审是怎么进到作品里的，不能写进公开展示的点评。
# 「登录后台完整体验了一遍」这类开头会暴露评审用了演示账号 / 游客身份，
# 读者（学生、家长、合作方）看了会问「你怎么登进去的」，也不像真实用户的话。
# 直接写看到的功能与体验，不写入场动作。
BAN_LOGIN = ['登录后台', '登录管理后台', '登录进来', '登录进去', '登进后台', '登录后',
             '以管理员身份', '以系统管理员身份', '用管理员身份', '以游客身份', '以用户身份',
             '管理员身份登录', '登录成功']
# 「巡览式」开头：走了一遍 / 逛了一圈 / 体验了一遍，配登录动作尤其像评审口吻。
BAN_TOUR = ['走了一遍', '逛了一圈', '体验了一遍', '完整体验了一遍', '过了一遍',
            '点了一遍', '完整体验了']
BAN_PHRASES = BAN_LOGIN + BAN_TOUR
MAX_COMMENT = 200          # 平台点评字数上限
TAIL_N = 16                # 结尾相似度检查取末尾字数

# ---------------------------------------------------------------- 建议句占比
# 不是每件作品都要提改进。点评里出现「如果能…」「期待下一版」这类建议句的比例
# 控制在 ~1/3：每件都以建议收尾，整页读下来就是「夸一段 + 挑一段」的固定腔调。
# 超过 SUGGEST_MAX_RATIO 只提示（软告警），不拦下。
SUGGEST_MARKERS = ['如果能', '如果再', '如果能再', '若后续', '后续可以', '后续若能',
                   '期待下一版', '期待下一', '还可以再', '可以再', '再打磨', '补上',
                   '补齐', '有待', '建议后续', '如果能补']
SUGGEST_MAX_RATIO = 0.5    # 带建议的点评占比上限

# ---------------------------------------------------------------- 总评起手
# 点评最忌写成材料复述：按「开场白→引导问题→回答结构」一路列下去，读者看完
# 不知道你对这件作品的判断是什么。第一句要给整体判断，不是材料名词。
LEAD_MATERIAL = ['开场白', '欢迎语', '问候语', '引导问题', '示例问题', '示例问句',
                 '三个问题', '三条问题', '三个引导', '回复逻辑', '回答', '提示词',
                 '人设', '角色设定', '知识库', '插件', '模型', '配置', '界面', '页面',
                 '首页', '配色', '排版', '图标', '按钮', '列表页', '详情页', '表单',
                 '功能', '模块', '栏目', '导航栏', '卡片']
LEAD_HEAD = 14             # 首句前多少字内出现材料名词，就认为是从材料起笔

# ---------------------------------------------------------------- 点评门槛
# 达到这条线就要写平台点评——不只甄选，候选也要写。
# 候选点评同样公开展示：运营复核时直接有稿，不用回头补。
COMMENT_MIN_TOTAL = 80     # 总分 ≥ 80 即需点评
COMMENT_EVIDENCE = ('A', 'B')   # 只有证据 A/B 档才写（C/D 档材料不足以支撑公开点评）
SEL_TOTAL = 85             # 建议甄选线（≥85 且有点评才进甄选清单）


def check_review(sections):
    """对整份评审做质量自检，返回问题列表（空 = 通过）。"""
    issues = []
    tails = {}
    for sec in sections:
        dims = sec.get('dims') or KIND_DIMS[sec['kind']]
        dsum = sum(m for _, m in dims)
        if dsum != 100:
            issues.append(f"[{sec['name']}] 维度表满分合计 {dsum}，应为 100")
        for w in sec.get('works', []):
            tag = f"[{w.get('wid')}]"
            dv = w.get('dims')
            if dv is None:
                continue
            # 达到点评线却没写点评 → 提示（不是硬错，--strict 才会拦）
            total = sum(dv)
            ev = (w.get('evidence') or '').strip().upper()
            if total >= COMMENT_MIN_TOTAL and ev in COMMENT_EVIDENCE \
                    and not (w.get('comment') or '').strip():
                tier = '建议甄选' if total >= SEL_TOTAL else '候选'
                issues.append(f"{tag} {tier}档（{total} 分）缺少平台点评，需补写")
            if len(dv) != len(dims):
                extra = ''
                if sec.get('kind') in ('web', 'pic') and len(dv) == 4 and len(dims) == 5:
                    extra = ('（旧口径 4 维：UI 视觉 25 已拆为 视觉设计15 + 细节质感10，'
                             '用 scripts/migrate_dims.py 可快速迁移，但建议按新口径重评）')
                issues.append(f"{tag} 打分项 {len(dv)} 个，维度表 {len(dims)} 项{extra}")
            for (n, m), v in zip(dims, dv):
                if v > m:
                    issues.append(f"{tag} 「{n}」{v} 分超过满分 {m}")
            c = (w.get('comment') or '').strip()
            if c:
                if len(c) > MAX_COMMENT:
                    issues.append(f"{tag} 点评 {len(c)} 字，超过 {MAX_COMMENT} 字上限")
                hit = [k for k in BAN_WORDS if k in c]
                if hit:
                    issues.append(f"{tag} 点评含评审依据措辞：{hit}")
                hit2 = [k for k in BAN_PHRASES if k in c]
                if hit2:
                    issues.append(f"{tag} 点评含入场动作/巡览式话术：{hit2}（改为直接写功能与体验）")
                t = c[-TAIL_N:]
                tails.setdefault(t, []).append(w.get('wid'))
                # 首句是否从材料名词起笔（说明在复述配置，缺整体判断）
                first = re.split(r'[。！？；\n]', c)[0][:LEAD_HEAD]
                hit3 = [k for k in LEAD_MATERIAL if k in first]
                if hit3:
                    issues.append(f"{tag} 点评从材料名词「{hit3[0]}」起笔，像在复述配置；"
                                  f"第一句改成整体判断（见 personas.md「总评起手」）")
    for t, ids in tails.items():
        if len(ids) > 1:
            issues.append(f"点评结尾雷同（…{t}）：作品 {ids}")
    # 建议句占比：软提示
    cmts = [c for sec in sections for c in ((w.get('comment') or '').strip()
                                            for w in sec.get('works', [])) if c]
    if len(cmts) >= 3:
        sug = [c for c in cmts if any(m in c for m in SUGGEST_MARKERS)]
        ratio = len(sug) / len(cmts)
        if ratio > SUGGEST_MAX_RATIO:
            issues.append(
                f"带建议句的点评 {len(sug)}/{len(cmts)}（{ratio:.0%}），超过 {SUGGEST_MAX_RATIO:.0%}；"
                f"目标约 1/3，把部分作品的「如果能…/期待下一版」改成干脆的肯定收尾")
    return issues
