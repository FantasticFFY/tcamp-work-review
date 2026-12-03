# Tcamp 作品甄选点评 skill

给 Tcamp 班级的学生作品做甄选评审：读取作品 → 按类型打分 → 为优秀作品写可公开展示的点评 → 出一份 HTML 报告，运营照着清单去后台点甄选、粘点评。

## 安装

把整个 `tcamp-work-review` 文件夹放到本机 skills 目录：

```bash
# 用户级（推荐，所有项目可用）
~/.workbuddy/skills/tcamp-work-review/
```

放好后在本轮对话里让 AI 加载它，或直接说「用作品甄选 skill 跑一下 11634 这个班」。

## 依赖

```bash
# 必需（文档 / 图片类）
pip install pypdf python-docx python-pptx pillow

# 音频 / 视频类才需要
pip install faster-whisper imageio-ffmpeg
```

用 WorkBuddy 自带的 Python 更省事，例如：
`~/.workbuddy/binaries/python/envs/default/bin/pip install ...`

## 鉴权（取数用）

脚本按以下顺序自动找凭据，不用手工配置：

1. 本机装了 **tcampos skill** 且已登录 → 自动复用它的 `.skills-data/tcampos/.env`
2. 环境变量 `TIPE_TOKEN`
3. 环境变量 `TCAMPOS_ACCOUNT` + `TCAMPOS_PASSWD`（脚本自行登录，token 缓存到 `~/.tcampos/token`）

也可以直接指定：`TCAMPOS_ENV=/path/to/.env` 或 `TCAMPOS_SCRIPTS=/path/to/tcampos/scripts`。

## 跑一遍

```bash
cd 你的工作目录

# 1 取数：班级 → 作品上传任务 → 已完成作品
python3 ~/.workbuddy/skills/tcamp-work-review/scripts/fetch_works.py --camp 11634 --limit 5

# 2 解析：文档提取正文 / 图片下载 / 音频转写 / 视频抽帧
python3 ~/.workbuddy/skills/tcamp-work-review/scripts/parse_works.py works.json --dir data/parsed

# 3 评分 + 写点评（这一步交给 AI）
#    读 data/parsed/text/*.txt，按 assets/review.example.json 写 review.json

# 4 出报告
python3 ~/.workbuddy/skills/tcamp-work-review/scripts/build_report.py review.json \
    --works works.json --out 作品甄选评审报告.html
```

先跑 5 件看效果，确认分数尺度和点评语气后再全量（`--all`）。

**谁能拿到点评**：总分 ≥80 且证据 A/B 的都要写——建议甄选（≥85）和候选（80–84）一样，
候选件运营复核时直接有稿可用；<80 或 C/D 档只写 `short` 简评。`--strict` 出报告时会拦下「该写没写」的作品。

## 产物

- `works.json` / `parsed.json` / `review.json`：中间数据，可复跑
- `作品甄选评审报告.html`：单文件，双击就能打开，可直接转发
  - 分数分布、分类型分节、每节头部有 tcampos 后台任务详情入口
  - 甄选操作清单：可勾选、一键复制点评、点「查看分析」跳到卡片并高亮
  - 每件作品带「复制 UID」：一键复制该作品 UID，到后台任务页（入口在各分节头部）检索框粘贴即直达这条记录
    （不做自动搜索：跨域限制下本地报告无法操作后台页面输入框）

## 数据说明

- 只调用 tcampos 的**只读查询**接口（班级、任务、作品记录），不做任何写操作
- 作品资源下载到本地工作目录解析，不上传到任何第三方
- 音频转写用本地 faster-whisper 模型，不出网
- 凭据只从本机 `.env` / 环境变量读取，不写入报告、不进版本库

## 目录

```
tcamp-work-review/
├── SKILL.md                 # AI 读的操作手册
├── README.md                # 本文件
├── scripts/
│   ├── fetch_works.py       # 步骤 1 取数
│   ├── parse_works.py       # 步骤 2 解析
│   ├── build_report.py      # 步骤 4 出报告
│   ├── review_schema.py     # 维度表 / 视角库 / 自检规则
│   ├── migrate_dims.py      # 旧 4 维 review.json → 新 5 维（机械迁移）
│   └── tcampos_client.py    # 取数客户端
├── references/
│   ├── rubric.md            # 评分口径 v1.0
│   └── personas.md          # 八种点评视角库
└── assets/
    ├── works.example.json   # 取数产物示例
    └── review.example.json  # 评分产物示例（照着填）
```
