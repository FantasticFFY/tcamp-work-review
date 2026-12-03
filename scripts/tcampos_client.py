#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
tcampos 取数客户端。

取数有两条路，按优先级自动选择：
1. 复用本机已安装的 tcampos skill（推荐，能直接沿用它的登录态）
   可用环境变量 TCAMPOS_SCRIPTS 指定其 scripts 目录
2. 内置轻量实现：账号密码登录拿 tipe_token，再直连接口

只需要标准库。登录态缓存到 ~/.tcampos/token。
"""

import glob
import json
import os
import sys
import urllib.error
import urllib.request

# Windows 控制台默认 GBK，tcampos skill 客户端会打印 emoji，严格模式会抛
# UnicodeEncodeError 并触发无谓的回退。只放宽错误策略，不改输出编码。
try:
    sys.stdout.reconfigure(errors='replace')
except (AttributeError, OSError, ValueError):
    pass

BASE = 'https://tcampos.qq.com/api'
LOGIN_URL = 'https://tcamp.qq.com/api/account/passwdLogin'
TOKEN_FILE = os.path.expanduser('~/.tcampos/token')


# ---------------------------------------------------------------- 复用 tcampos skill
def find_tcampos_scripts():
    """返回本机 tcampos skill 的 scripts 目录，找不到返回 None。"""
    env = os.environ.get('TCAMPOS_SCRIPTS')
    if env and os.path.isdir(env):
        return env
    for root in ('~/.workbuddy/skills', '~/.codebuddy/skills'):
        for p in glob.glob(os.path.expanduser(root + '/*/scripts/tcampos_api.py')):
            return os.path.dirname(p)
        for p in glob.glob(os.path.expanduser(root + '/*/*/scripts/tcampos_api.py')):
            return os.path.dirname(p)
    return None


def find_config():
    """找 tcampos 的 .env 凭据文件（含 TCAMPOS_ACCOUNT / TIPE_TOKEN）。"""
    env = os.environ.get('TCAMPOS_ENV')
    if env and os.path.exists(env):
        return env
    rel = '.skills-data/tcampos/.env'
    cands = [os.path.join(os.getcwd(), rel)]
    # 以点开头的隐藏目录不会被 glob 的 * 匹配，需显式列出
    cands += [os.path.expanduser(p) for p in (
        '~/.workbuddy/.skills-data/tcampos/.env',
        '~/.codebuddy/.skills-data/tcampos/.env',
        '~/.workbuddy/skills/tcampos/.env',
        '~/.codebuddy/skills/tcampos/.env',
    )]
    cands += glob.glob(os.path.expanduser('~/*/' + rel))
    cands += glob.glob(os.path.expanduser('~/*/*/' + rel))
    for p in cands:
        if os.path.exists(p):
            return p
    return None


def read_env_token(path):
    """从 .env 里读 TIPE_TOKEN / 账号密码。"""
    if not path:
        return None, None, None
    token = account = passwd = None
    for line in open(path, encoding='utf-8', errors='ignore'):
        line = line.strip()
        if line.startswith('#') or '=' not in line:
            continue
        k, v = line.split('=', 1)
        v = v.strip().strip('"').strip("'")
        if k.strip() == 'TIPE_TOKEN':
            token = v
        elif k.strip() == 'TCAMPOS_ACCOUNT':
            account = v
        elif k.strip() == 'TCAMPOS_PASSWD':
            passwd = v
    return token, account, passwd


class Client:
    """统一封装：.post(path, data) -> dict"""

    def __init__(self):
        self.scripts = find_tcampos_scripts()
        self.cfg = find_config()
        self._api = None
        self.token = os.environ.get('TIPE_TOKEN') or os.environ.get('TCAMPOS_TOKEN')
        self._account = os.environ.get('TCAMPOS_ACCOUNT')
        self._passwd = os.environ.get('TCAMPOS_PASSWD')
        if self.cfg:
            t, a, p = read_env_token(self.cfg)
            self.token = self.token or t
            self._account = self._account or a
            self._passwd = self._passwd or p
        if self.scripts and (self.cfg or self.token):
            import sys
            sys.path.insert(0, self.scripts)
            try:
                from tcampos_api import get_api_client          # noqa
                # 必须传绝对路径：它的默认路径相对 CWD，易找不到
                self._api = get_api_client(config_file=self.cfg, tipe_token=self.token)
            except Exception as e:
                print(f'[info] 未复用 tcampos skill 客户端（{str(e)[:80]}），改用内置实现')
                self._api = None
        if self._api is None and not self.token:
            self.token = self._load_token()

    # ---- token ----
    def _load_token(self):
        if os.path.exists(TOKEN_FILE):
            try:
                return open(TOKEN_FILE).read().strip() or None
            except Exception:
                return None
        return None

    def login(self, account=None, passwd=None):
        account = account or self._account
        passwd = passwd or self._passwd
        if not (account and passwd):
            raise SystemExit(
                '未配置 tcampos 账号。请设置环境变量 TCAMPOS_ACCOUNT / TCAMPOS_PASSWD，'
                '或先在 WorkBuddy 里安装并登录 tcampos skill。'
            )
        req = urllib.request.Request(
            LOGIN_URL,
            data=json.dumps({'Account': account, 'Passwd': passwd}).encode(),
            headers={'Content-Type': 'application/json'},
        )
        with urllib.request.urlopen(req, timeout=30) as r:
            set_cookie = r.headers.get_all('Set-Cookie') or []
            body = json.loads(r.read().decode())
        token = None
        for c in set_cookie:
            if 'tipe_token' in c:
                token = c.split('tipe_token=')[1].split(';')[0]
                break
        if not token:
            raise SystemExit(f'登录未返回 tipe_token：{body}')
        os.makedirs(os.path.dirname(TOKEN_FILE), exist_ok=True)
        open(TOKEN_FILE, 'w').write(token)
        os.chmod(TOKEN_FILE, 0o600)
        self.token = token
        return token

    # ---- 请求 ----
    def post(self, path, data, _retry=True):
        """发请求。登录态失效时（token 过期但有账号密码）自动重登后重试一次。"""
        r = None
        try:
            r = self._post_once(path, data)
        except SystemExit as e:
            if not (_retry and self._account):
                raise
            r = None
            err = str(e)
        else:
            err = ((r.get('Response') or {}).get('Error') or {}).get('Message') or ''
            if r.get('Code') in (0, None):
                return r
        # 走到这里说明失败：登录态问题且能重登 → 重来一次
        if _retry and self._account and ('登录' in err or '401' in err or r is None):
            print('[info] 登录态失效，用账号密码重新登录…')
            self._api = None
            self.token = None
            self.login()
            return self.post(path, data, _retry=False)
        raise SystemExit(f'接口 {path} 失败：{err or r}')

    def _post_once(self, path, data):
        if self._api is not None:
            try:
                return self._api.post(path, data)
            except Exception as e:      # 登录态失效等 → 回退内置
                print(f'[warn] tcampos skill 调用失败，改用内置实现：{e}')
                self._api = None
        if not self.token:
            self.login()
        req = urllib.request.Request(
            BASE + path,
            data=json.dumps(data).encode(),
            headers={'Content-Type': 'application/json', 'Cookie': f'tipe_token={self.token}'},
        )
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            raise SystemExit(f'接口 {path} 返回 {e.code}：{e.read().decode()[:200]}')


# ---------------------------------------------------------------- 三个取数接口
def list_camp(c, name=None, slug=None, page_size=20):
    """按名称或 slug 查班级。"""
    f = {}
    if slug:
        f['CampSlugList'] = [slug]
    if name:
        f['Name'] = name
    r = c.post('/camp/listCamp', {'Filter': f, 'PageSize': page_size, 'PageNum': 1, 'Sort': []})
    return unwrap(r).get('Entries') or []


def list_camp_task(c, camp_id, page_size=50):
    """列出班级全部任务。"""
    r = c.post('/task/listCampTask', {
        'CampID': camp_id, 'PageSize': page_size, 'PageNum': 1, 'Sort': []})
    res = unwrap(r)
    return res.get('Entries') or res.get('Tasks') or []


def list_user_task_record(c, task_id, status_list=(2,), page_size=20, page_num=1):
    """作品上传任务的提交记录。status_list=(2,) 表示只要已完成的。"""
    r = c.post('/task/listUserTaskRecord', {
        'TaskID': task_id,
        'Filter': {'Keyword': '', 'UserName': '', 'OpStatus': list(status_list),
                   'Exercise': {'PassStatusList': []}, 'Creation': {}},
        'PageSize': page_size, 'PageNum': page_num, 'Sort': [],
    })
    return unwrap(r)


def unwrap(r):
    """剥掉 {Code, Response:{Result}} 外壳；失败时抛错。"""
    if isinstance(r, dict) and r.get('Code') not in (0, None):
        err = (r.get('Response') or {}).get('Error') or {}
        raise SystemExit(f"接口报错 {r.get('Code')}：{err.get('Message') or r}")
    return (r.get('Response') or {}).get('Result') or r
