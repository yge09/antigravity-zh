#!/usr/bin/env python3
"""Antigravity 中文界面补丁工具 (agzh)

用法：
  python3 agzh.py status              查看当前安装状态
  python3 agzh.py install [--resign]  安装/更新中文补丁（需先退出 Antigravity）
  python3 agzh.py restore             还原为官方英文版
  python3 agzh.py build [-o 路径]     只生成打过补丁的 app.asar，不改动应用（用于检查）
  python3 agzh.py extract             从当前已安装的应用里提取界面英文字符串，
                                      生成 locales/untranslated.json（用于补充词典）

可选参数：
  --app /path/to/Antigravity.app      默认 /Applications/Antigravity.app
"""
import argparse
import hashlib
import json
import os
import plistlib
import re
import shutil
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
from asar import Asar  # noqa: E402

PATCH_VERSION = '1.0.0'
MARKER = '/* AGZH-PATCH'
DEFAULT_APP = '/Applications/Antigravity.app'
PRELOAD = '/dist/preload.js'
LOCALE = os.path.join(ROOT, 'locales', 'zh-CN.json')
PATTERNS = os.path.join(ROOT, 'locales', 'patterns.json')
TRANSLATOR = os.path.join(ROOT, 'src', 'translator.js')
BACKUP_DIR = os.path.join(ROOT, 'backups')


# ---------------------------------------------------------------- helpers
def info(msg):
    print('  ' + msg)


def die(msg, code=1):
    print('\n[错误] ' + msg)
    sys.exit(code)


def paths(app):
    res = os.path.join(app, 'Contents', 'Resources')
    return {
        'asar': os.path.join(res, 'app.asar'),
        'plist': os.path.join(app, 'Contents', 'Info.plist'),
        'ls': os.path.join(res, 'bin', 'language_server'),
    }


def app_version(app):
    with open(paths(app)['plist'], 'rb') as f:
        return plistlib.load(f).get('CFBundleShortVersionString', 'unknown')


def is_running():
    try:
        out = subprocess.run(['pgrep', '-x', 'Antigravity'], capture_output=True, text=True)
        return out.returncode == 0
    except FileNotFoundError:
        return False


def is_patched(asar):
    try:
        return MARKER.encode() in asar.read(PRELOAD)
    except Exception:
        return False


def load_dict():
    with open(LOCALE, encoding='utf-8') as f:
        d = json.load(f)
    # 过滤：值为空 / 与原文相同 / 值本身又是词典的 key（防止循环）
    clean = {k: v for k, v in d.items() if isinstance(v, str) and v.strip() and v != k}
    return clean


def build_injection():
    d = load_dict()
    with open(PATTERNS, encoding='utf-8') as f:
        pats = json.load(f)
    js = open(TRANSLATOR, encoding='utf-8').read()
    js = js.replace('/*__AGZH_DICT__*/ {}', json.dumps(d, ensure_ascii=False, separators=(',', ':')))
    js = js.replace('/*__AGZH_PATTERNS__*/ []', json.dumps(pats, ensure_ascii=False, separators=(',', ':')))
    js = js.replace('/*__AGZH_VERSION__*/', PATCH_VERSION)
    return js, len(d), len(pats)


def backup_path(version):
    return os.path.join(BACKUP_DIR, version)


def ensure_backup(app, asar):
    """备份未打补丁的原始 app.asar 与 Info.plist（每个应用版本只备份一次）。"""
    ver = app_version(app)
    bdir = backup_path(ver)
    p = paths(app)
    if os.path.exists(os.path.join(bdir, 'app.asar')):
        return bdir
    if is_patched(asar):
        die('当前 app.asar 已被修改但找不到对应版本 %s 的备份，无法安全继续。\n'
            '请重新安装官方 Antigravity 后再运行。' % ver)
    os.makedirs(bdir, exist_ok=True)
    shutil.copy2(p['asar'], os.path.join(bdir, 'app.asar'))
    shutil.copy2(p['plist'], os.path.join(bdir, 'Info.plist'))
    info('已备份原始文件到 %s' % bdir)
    return bdir


def patched_asar_from(original_asar_path, out_path):
    a = Asar(original_asar_path)
    pre = a.read(PRELOAD).decode('utf-8')
    if MARKER in pre:
        pre = pre[:pre.index(MARKER)].rstrip() + '\n'
    js, n_dict, n_pat = build_injection()
    a.write(PRELOAD, (pre + '\n' + js + '\n').encode('utf-8'))
    header_hash = a.save(out_path)
    return header_hash, n_dict, n_pat


def update_plist_hash(plist_path, header_hash):
    with open(plist_path, 'rb') as f:
        pl = plistlib.load(f)
    integ = pl.get('ElectronAsarIntegrity')
    if not integ or 'Resources/app.asar' not in integ:
        return False
    integ['Resources/app.asar']['hash'] = header_hash
    with open(plist_path, 'wb') as f:
        plistlib.dump(pl, f, fmt=plistlib.FMT_XML)
    return True


def permission_hint(err):
    die('没有权限写入应用目录：%s\n\n'
        'macOS 会阻止终端修改其他开发者签名的应用。请到：\n'
        '  系统设置 → 隐私与安全性 → App 管理（App Management）\n'
        '把你正在使用的“终端 / iTerm”打开开关，然后重新运行本命令。' % err)


def resign(app):
    info('正在对应用重新进行本地（ad-hoc）签名…')
    r = subprocess.run(['codesign', '--force', '--deep', '--sign', '-', app], capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stderr)
        die('重新签名失败。')
    info('签名完成。首次启动若提示访问钥匙串，请点击“始终允许”。')


# ---------------------------------------------------------------- commands
def cmd_status(args):
    p = paths(args.app)
    if not os.path.exists(p['asar']):
        die('找不到 %s' % p['asar'])
    a = Asar(p['asar'])
    ver = app_version(args.app)
    print('应用路径   : %s' % args.app)
    print('应用版本   : %s' % ver)
    print('补丁状态   : %s' % ('已安装中文补丁' if is_patched(a) else '未安装（官方英文版）'))
    print('原始备份   : %s' % ('有' if os.path.exists(os.path.join(backup_path(ver), 'app.asar')) else '无'))
    print('词典条目   : %d' % len(load_dict()))
    print('应用运行中 : %s' % ('是' if is_running() else '否'))


def cmd_build(args):
    p = paths(args.app)
    src = p['asar']
    a = Asar(src)
    if is_patched(a):
        bak = os.path.join(backup_path(app_version(args.app)), 'app.asar')
        if os.path.exists(bak):
            src = bak
    out = args.output or os.path.join(ROOT, 'build', 'app.asar')
    os.makedirs(os.path.dirname(out), exist_ok=True)
    h, n_dict, n_pat = patched_asar_from(src, out)
    print('已生成 %s' % out)
    print('  词典 %d 条，规则 %d 条，头部 SHA256 = %s' % (n_dict, n_pat, h))


def cmd_install(args):
    p = paths(args.app)
    if not os.path.exists(p['asar']):
        die('找不到 Antigravity：%s' % args.app)
    if is_running() and not args.force:
        die('检测到 Antigravity 正在运行。请先完全退出（⌘Q）后再安装。')
    print('==> 安装 Antigravity 中文补丁 v%s' % PATCH_VERSION)
    a = Asar(p['asar'])
    info('应用版本：%s' % app_version(args.app))
    bdir = ensure_backup(args.app, a)
    tmp = p['asar'] + '.agzh-tmp'
    try:
        h, n_dict, n_pat = patched_asar_from(os.path.join(bdir, 'app.asar'), tmp)
        # 自检：能正常解析且含补丁标记
        if not is_patched(Asar(tmp)):
            die('生成的 app.asar 自检失败，已中止，应用未被修改。')
        os.replace(tmp, p['asar'])
        update_plist_hash(p['plist'], h)
    except PermissionError as e:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass
        permission_hint(e)
    info('已写入补丁（词典 %d 条，规则 %d 条）' % (n_dict, n_pat))
    if args.resign:
        resign(args.app)
    print('\n完成！重新打开 Antigravity 即可看到中文界面。')
    print('  ⌃⌥⇧L  中英文切换    ⌃⌥⇧C  复制未翻译文本')


def cmd_restore(args):
    p = paths(args.app)
    if is_running() and not args.force:
        die('检测到 Antigravity 正在运行。请先完全退出（⌘Q）后再还原。')
    ver = app_version(args.app)
    bdir = backup_path(ver)
    if not os.path.exists(os.path.join(bdir, 'app.asar')):
        if not is_patched(Asar(p['asar'])):
            print('当前已是官方英文版，无需还原。')
            return
        die('找不到版本 %s 的备份。可重新下载安装官方 Antigravity 来还原。' % ver)
    try:
        shutil.copy2(os.path.join(bdir, 'app.asar'), p['asar'])
        shutil.copy2(os.path.join(bdir, 'Info.plist'), p['plist'])
    except PermissionError as e:
        permission_hint(e)
    print('已还原为官方英文版（%s）。' % ver)
    if args.resign:
        resign(args.app)


def find_ui_bundle(ls_path):
    """language_server 二进制内嵌了一个 zip，其中 main.js 即前端界面代码。"""
    import struct
    import zlib
    data = open(ls_path, 'rb').read()
    for m in re.finditer(rb'PK\x03\x04', data):
        o = m.start()
        try:
            _, _, meth, _, _, _, cs, us, nl, el = struct.unpack('<HHHHHIIIHH', data[o + 4:o + 30])
        except struct.error:
            continue
        if nl == 7 and data[o + 30:o + 37] == b'main.js' and us > 1_000_000:
            start = o + 30 + nl + el
            raw = data[start:start + cs]
            return zlib.decompress(raw, -15) if meth == 8 else raw
    return None


def cmd_extract(args):
    p = paths(args.app)
    print('==> 从 %s 提取界面字符串…' % p['ls'])
    js = find_ui_bundle(p['ls'])
    if js is None:
        die('未能在 language_server 中找到前端代码（应用结构可能已变化）。')
    os.makedirs(os.path.join(ROOT, 'build'), exist_ok=True)
    bundle = os.path.join(ROOT, 'build', 'hub_main.js')
    open(bundle, 'wb').write(js)
    allf = os.path.join(ROOT, 'build', 'strings_all.json')
    subprocess.run([sys.executable, os.path.join(ROOT, 'tools', 'extract_strings.py'), bundle, allf], check=True)
    items = json.load(open(allf, encoding='utf-8'))
    d = load_dict()
    todo = [x['en'] for x in items if x['en'] not in d]
    out = os.path.join(ROOT, 'locales', 'untranslated.json')
    json.dump({k: '' for k in todo}, open(out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('共 %d 条候选字符串，其中 %d 条尚未翻译 → %s' % (len(items), len(todo), out))
    print('翻译后可用：python3 agzh.py merge 合并进词典。')


def cmd_merge(args):
    src = args.file or os.path.join(ROOT, 'locales', 'untranslated.json')
    add = json.load(open(src, encoding='utf-8'))
    d = json.load(open(LOCALE, encoding='utf-8'))
    n = 0
    for k, v in add.items():
        if isinstance(v, str) and v.strip() and v != k:
            d[k] = v
            n += 1
    json.dump(dict(sorted(d.items(), key=lambda x: x[0].lower())), open(LOCALE, 'w', encoding='utf-8'),
              ensure_ascii=False, indent=1)
    print('已合并 %d 条到 %s（共 %d 条）。重新运行 install 生效。' % (n, LOCALE, len(d)))


def main():
    ap = argparse.ArgumentParser(description='Antigravity 中文界面补丁')
    ap.add_argument('--app', default=DEFAULT_APP, help='Antigravity.app 路径')
    sub = ap.add_subparsers(dest='cmd')
    sub.add_parser('status')
    b = sub.add_parser('build')
    b.add_argument('-o', '--output')
    for name in ('install', 'restore'):
        s = sub.add_parser(name)
        s.add_argument('--resign', action='store_true', help='修改后对应用做 ad-hoc 重新签名')
        s.add_argument('--force', action='store_true', help='即使应用在运行也继续（不推荐）')
    sub.add_parser('extract')
    m = sub.add_parser('merge')
    m.add_argument('file', nargs='?')
    args = ap.parse_args()
    fn = {'status': cmd_status, 'build': cmd_build, 'install': cmd_install, 'restore': cmd_restore,
          'extract': cmd_extract, 'merge': cmd_merge}.get(args.cmd)
    if not fn:
        ap.print_help()
        return
    fn(args)


if __name__ == '__main__':
    main()
