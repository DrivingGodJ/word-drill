#!/usr/bin/env python3
"""四六级补词：按每日目标自动补足；未设目标时沿用候选确认与 48 小时配额。

python3 scripts/add-cet-words.py --dry-run
python3 scripts/add-cet-words.py --no-commit --progress-file progress.json
python3 scripts/add-cet-words.py --repo /path/to/clean/main/checkout
python3 scripts/add-cet-words.py --repo /var/lib/worddrill/repo --progress-repo /var/lib/worddrill/progress.git --dry-run

直接读取 WordDrill 公开四级、六级词表，优先选难度高且资料齐全的词。
服务器通过 --daily-target 或 WORDDRILL_CET_DAILY_TARGET 设置备词目标，未配置时沿用词库元数据。
按缺口直接入库，保留历史拒绝与质量门槛。
未设目标时，--force 只跳过候选储备判断，不跳过旧模式的入库限制。
依赖 Python 标准库与 Git；本机可复用 gh 登录，服务器可用仓库部署密钥；无需模型。
"""
from __future__ import annotations

import argparse
import base64
import fcntl
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORDS_FILE = ROOT / 'data/words.json'
PENDING_FILE = ROOT / 'data/cet-pending.json'
STATE_FILE = ROOT / 'scripts/cet-state.json'
CACHE_DIR = ROOT / 'scripts/.cache-cet'
WORDLIST_REPO = 'DrivingGodJ/worddrill-wordlists'
BOOKS = {'CET4': 'wordlists/cet4.json', 'CET6': 'wordlists/cet6.json'}
PROGRESS_REPO = 'DrivingGodJ/worddrill-data'
DATA_REPO = PROGRESS_REPO
PROGRESS_FILE = 'progress.json'
WINDOW_DAYS, LIMIT, MIN_FRESH, BATCH_SIZE = 2, 7, 15, 10
MAX_SUPPLY = 14
MAX_DAILY_WORD_TARGET = 160
def gh(endpoint: str, allow_404: bool = False, accept: str = 'application/vnd.github+json') -> str:
    if shutil.which('gh') is None:
        request = urllib.request.Request(f'https://api.github.com/{endpoint}',
                                         headers={'Accept': accept, 'User-Agent': 'WordDrill'})
        try:
            with urllib.request.urlopen(request, timeout=45) as response:
                return response.read().decode('utf-8')
        except urllib.error.HTTPError as error:
            if allow_404 and error.code == 404:
                return ''
            sys.exit(f'GitHub 读取失败：HTTP {error.code}（{endpoint}）')
        except (urllib.error.URLError, TimeoutError) as error:
            sys.exit(f'GitHub 读取失败（{endpoint}）：{error}')
    p = subprocess.run(['gh', 'api', '-H', f'Accept: {accept}', endpoint], capture_output=True, text=True)
    if p.returncode:
        if allow_404 and '(HTTP 404)' in p.stderr:
            return ''
        sys.exit(f'GitHub 读取失败：{p.stderr.strip()[:300]}')
    return p.stdout


def git(*args: str, repo: Path | None = None) -> str:
    p = subprocess.run(['git', '-C', str(repo or ROOT), *args], capture_output=True, text=True)
    if p.returncode:
        sys.exit(f"git {' '.join(args)} 失败：{p.stderr.strip()[:300]}")
    return p.stdout


def sync_repo() -> None:
    if git('branch', '--show-current').strip() != 'main':
        sys.exit('自动补词只能在 main 发布；开发预演请用 --dry-run 或 --no-commit。')
    if git('remote', 'get-url', 'origin').strip() not in (
            f'https://github.com/{DATA_REPO}.git', f'git@github.com:{DATA_REPO}.git'):
        sys.exit('origin 与指定的私有数据仓库不匹配，停止自动发布。')
    if git('status', '--porcelain').strip():
        sys.exit('工作副本有未提交改动，停止补词，避免顺带发布其它改动。')
    git('pull', '--ff-only', '-q', 'origin', 'main')
    if git('rev-list', '--count', 'origin/main..HEAD').strip() != '0':
        sys.exit('main 有未推送提交，停止补词，请先处理这些提交。')


def contains_head(text: str, head: str) -> bool:
    return bool(re.search(rf'(?<![a-z]){re.escape(head)}(?![a-z])', text, re.IGNORECASE))


def complete_sentence(text: str, head: str) -> bool:
    return (5 <= len(text.split()) <= 35 and len(text) <= 240
            and bool(re.match(r'^["“\(]?[A-Z]', text))
            and bool(re.search(r'[.!?]["”\)]?$', text))
            and not re.search(r'\.{2,}|…|_{2,}|<[^>]+>', text)
            and contains_head(text, head))


def chinese(text: str) -> bool:
    return bool(re.search(r'[\u4e00-\u9fff]', text))


def spelling_tag(level: str) -> str:
    return '只认' if level == 'CET6' else '拼写'


def word_requires_writing(tags: list[str] | None, spelling: str = 'auto') -> bool:
    if spelling == 'off':
        return False
    if spelling == 'all':
        return True
    t = tags or []
    if '拼写' in t:
        return True
    if '只认' in t:
        return False
    return ('CET6' not in t or 'CET4' in t or '手动添加' in t
            or any(re.fullmatch(r'Unit\d+', tag, re.I) for tag in t))


def load_public_words(path: str) -> list[dict]:
    # 两份词表均超过 Contents API 普通 JSON 的 1 MB 限制。raw 媒体类型直接返回文件。
    data = json.loads(gh(f'repos/{WORDLIST_REPO}/contents/{path}?ref=main', accept='application/vnd.github.raw+json'))
    if not isinstance(data, dict) or not isinstance(data.get('words'), list) or not data['words']:
        raise ValueError(f'公开词表 {path} 格式错误或为空，停止补词。')
    return data['words']


def build_scored_candidates() -> list[tuple[int, int, dict]]:
    out = []
    seen_ids, seen_words = set(), set()
    cet4_ids, cet4_words = set(), set()
    # 四级与六级的交集按四级要求拼写，词条 ID 沿用公开词表。
    for level, path in BOOKS.items():
        for raw in load_public_words(path):
            if not isinstance(raw, dict) or not all(isinstance(raw.get(k), str) and raw[k].strip() for k in ('id', 'word')):
                continue
            key = raw['word'].strip().casefold()
            if level == 'CET4':
                cet4_ids.add(raw['id'])
                cet4_words.add(key)
            if raw['id'] in seen_ids or key in seen_words or not eligible(raw):
                continue
            seen_ids.add(raw['id'])
            seen_words.add(key)
            requirement = 'CET4' if raw['id'] in cet4_ids or key in cet4_words else level
            item = {**raw, 'tags': [spelling_tag(requirement)],
                    'exampleSource': f'WordDrill 公开{level}词表',
                    'selection': {'source': WORDLIST_REPO, 'level': level, 'path': path}}
            difficulty = raw.get('difficulty')
            difficulty = difficulty if type(difficulty) is int and 1 <= difficulty <= 5 else 0
            richness = int(bool(raw.get('phonetic'))) + min(2, len(raw.get('collocations') or []))
            out.append((difficulty, richness, item))
    # 同难度优先资料齐全、在频率表中相对常见的词，缺排名的放最后。
    def sort_key(row):
        difficulty, richness, item = row
        freq = item.get('freq')
        rank = freq if type(freq) is int and freq > 0 else math.inf
        return -difficulty, -richness, rank, hashlib.sha256(item['id'].encode()).hexdigest()

    out.sort(key=sort_key)
    print(f'公开四级、六级词表提供 {len(out)} 个资料完整的不同词（含已入库词）')
    return out


def load_json(path: Path, fallback=None):
    if not path.exists() and fallback is not None:
        return fallback
    return json.loads(path.read_text(encoding='utf-8'))


def ids(value, label: str) -> list[str]:
    if not isinstance(value, list) or any(not isinstance(v, str) or not v for v in value):
        raise ValueError(f'{label} 必须是非空字符串数组；停止补词，未修改词库。')
    return list(dict.fromkeys(value))


def load_progress(args) -> dict:
    if getattr(args, 'progress_repo', None):
        repo = args.progress_repo.expanduser().resolve()
        if git('remote', 'get-url', 'origin', repo=repo).strip() not in (
                f'https://github.com/{PROGRESS_REPO}.git', f'git@github.com:{PROGRESS_REPO}.git'):
            sys.exit('私有进度仓库 origin 不匹配，停止补词。')
        # 只读部署密钥：只获取最新对象，不检出、提交或推送学习记录。
        git('fetch', '--depth=1', '-q', 'origin', 'main', repo=repo)
        progress = json.loads(git('show', f'FETCH_HEAD:{PROGRESS_FILE}', repo=repo))
    elif args.progress_file:
        progress = load_json(Path(args.progress_file))
    elif args.decisions_file:
        progress = {'words': {}, 'cet': load_json(Path(args.decisions_file))}
    elif getattr(args, 'data_repository', None):
        progress = json.loads(git('show', f'HEAD:{PROGRESS_FILE}'))
    else:
        raw = gh(f'repos/{PROGRESS_REPO}/contents/{PROGRESS_FILE}', allow_404=True)
        # 缺进度不能推断所有词未开始，更不能据此继续自动扩库。
        if not raw:
            raise ValueError('没有读到私有学习进度，停止补词；未修改任何数据。')
        progress = json.loads(base64.b64decode(json.loads(raw)['content']))
    if not isinstance(progress, dict) or not isinstance(progress.get('words'), dict):
        raise ValueError('学习进度格式错误，停止补词。')
    if any(not isinstance(p, dict) for p in progress['words'].values()):
        raise ValueError('学习记录格式错误，停止补词。')
    cet = progress.get('cet', {})
    if not isinstance(cet, dict):
        raise ValueError('候选确认格式错误，停止补词。')
    progress['cet'] = {k: ids(cet.get(k, []), k) for k in ('approved', 'rejected')}
    return progress


def quota_left(state: dict, at: datetime | None = None, limit=LIMIT) -> tuple[int, int]:
    cutoff = (at or datetime.now(timezone.utc)) - timedelta(days=WINDOW_DAYS)
    # 恰好满 48 小时的记录已过期；异常时间停止，不能悄悄丢掉占用的配额。
    times = [datetime.fromisoformat(it['at']) for it in state.get('added', [])]
    if any(t.tzinfo is None for t in times):
        raise ValueError('补词历史时间缺少时区，停止补词。')
    used = sum(t > cutoff for t in times)
    return max(0, limit - used), used


def supply_limits(words: list[dict], progress: dict, at: datetime, reserve_cap=MIN_FRESH) -> tuple[int, int, str]:
    """用已记录的数据控制补词余量；旧存档不伪造学习速度，先用参考量。"""
    timestamp = at.timestamp() * 1000
    day = 86400000
    records = [progress['words'][w['id']] for w in words if w['id'] in progress['words']]
    started = [p for p in records if p.get('stage', 'new') != 'new' or p.get('introducedAt', 0) or p.get('correct', 0) or p.get('wrong', 0)]
    last = max((p.get('lastSeen', 0) for p in started), default=0)
    late = sum(0 < p.get('due', 0) < timestamp - day for p in started)
    # ponytail: 30%/至少10词的积压线是保护阈值，不是经个人实验校准的最优参数。
    if started and late >= max(10, math.ceil(len(started) * .3)):
        return 0, min(3, reserve_cap), f'{late} 个词逾期超过一天，先消化复习'
    if last and last < timestamp - 7 * day:
        return 0, min(3, reserve_cap), '超过一周未学习，先消化现有词'
    introduced = [p['introducedAt'] for p in records if timestamp - 7 * day <= p.get('introducedAt', 0) <= timestamp and p.get('introducedAt', 0)]
    days = {datetime.fromtimestamp(t / 1000).astimezone().date() for t in introduced}
    limit, reason = LIMIT, '新词时间记录不足，先用 7 个参考量'
    if len(introduced) >= 6 and len(days) >= 3:
        span = min(7, max(3, math.floor((timestamp - min(introduced)) / day) + 1))
        rate = len(introduced) / span
        limit = min(MAX_SUPPLY, max(3, math.ceil(rate * WINDOW_DAYS)))
        reason = f'近 {span} 天开始 {len(introduced)} 个新词，按实际节奏调整'
    daily_limit = max(0, int(progress.get('settings', {}).get('newLimit', 10)))
    limit = min(limit, daily_limit * WINDOW_DAYS)
    # 准备约三天的新词储备，最多15个；不再逢日期就把固定数量塞进词库。
    reserve = min(reserve_cap, max(3, math.ceil(limit * 1.5)))
    return limit, reserve, reason


def eligible(item: dict) -> bool:
    return (all(isinstance(item.get(k), str) and item[k].strip() for k in ('id', 'word', 'pos', 'meaning', 'example', 'exampleZh'))
            and complete_sentence(item['example'], item['word']) and chinese(item['meaning']) and chinese(item['exampleZh'])
            and isinstance(item.get('collocations', []), list))


def add_candidate(words: list[dict], state: dict, item: dict, at: datetime) -> None:
    # 旧候选也以当前词库格式入库，原候选及已有词条不改写。
    tag = '拼写' if word_requires_writing(item.get('tags')) else '只认'
    level = item.get('selection', {}).get('level') or ('CET4' if tag == '拼写' else 'CET6')
    words.append({**item, 'tags': [tag]})
    state.setdefault('added', []).append({'word': item['word'], 'at': at.isoformat(timespec='seconds'), 'level': level})


def daily_capacity(words: list[dict], progress: dict, at: datetime) -> dict:
    """与网页一致：今天已练、现在到期、尚未开始的词各只算一次。"""
    today = at.astimezone(ZoneInfo('Asia/Shanghai')).date()
    timestamp = at.timestamp() * 1000
    counts = {'seen': 0, 'due': 0, 'fresh': 0}
    spelling = progress.get('settings', {}).get('spelling', 'auto')
    for word in words:
        p = progress['words'].get(word['id'], {})
        stage, due = p.get('stage', 'new'), p.get('due', 0)
        tags = word.get('tags', [])
        writing = word_requires_writing(tags, spelling)
        if writing and stage == 'mastered' and p.get('masteredBy') == 'recognize':
            stage, due = 'write', 0
        seen = p.get('lastSeen', 0)
        if seen and datetime.fromtimestamp(seen / 1000, ZoneInfo('Asia/Shanghai')).date() == today:
            counts['seen'] += 1
        elif stage == 'new' and not p.get('introducedAt'):
            counts['fresh'] += 1
        elif due <= timestamp:
            counts['due'] += 1
    return counts


def fill_daily_target(data: dict, pending: list[dict], state: dict, progress: dict,
                      at: datetime, target: int) -> tuple[list[dict], list[str]]:
    words = data['words']
    counts = daily_capacity(words, progress, at)
    missing = max(0, target - sum(counts.values()))
    print(f"每日目标 {target}：今日已练 {counts['seen']}，现在到期 {counts['due']}，未学 {counts['fresh']}；需补 {missing}")
    known_ids = {w['id'] for w in words}
    known_words = {w['word'].casefold() for w in words}
    studied_ids = progress['words'].keys()
    rejected = set(ids(state.get('rejected', []), '历史拒绝')) | set(progress['cet']['rejected'])
    state['rejected'] = sorted(rejected)
    added = []
    local_at = at.astimezone(ZoneInfo('Asia/Shanghai'))

    def take(items):
        for item in items:
            if len(added) >= missing:
                break
            if (item['id'] in known_ids or item['id'] in studied_ids or item['id'] in rejected
                    or item['word'].casefold() in known_words
                    or not eligible(item)):
                continue
            add_candidate(words, state, item, local_at)
            known_ids.add(item['id']); known_words.add(item['word'].casefold())
            added.append(item['word'])
            print(f"入库：{item['word']} {item['pos']} {item['meaning']}")

    if missing:
        candidates = [item for _, _, item in build_scored_candidates()]
        # 如果旧候选已获批准，仅在公开词表仍包含该 ID 时优先入库。
        approved = set(progress['cet']['approved']) & {w['id'] for w in pending}
        take(item for item in candidates if item['id'] in approved)
        take(candidates)
    if added:
        words.sort(key=lambda w: w['word'].lower())
        data['meta']['updated'] = local_at.date().isoformat()
    pending = [w for w in pending if w['id'] not in known_ids | rejected and w['word'].casefold() not in known_words]
    if len(added) < missing:
        print(f'公开词表中可入库的新词不足：仍差 {missing - len(added)} 词。')
    print(f'补词后今日覆盖 {sum(counts.values()) + len(added)}/{target} 个不同词。')
    return pending, added


def plan_update(data: dict, pending: list[dict], state: dict, progress: dict,
                min_fresh=MIN_FRESH, batch_size=BATCH_SIZE, force=False, at=None,
                *, daily_target: int | None = None) -> tuple[list[dict], list[str]]:
    at = at or datetime.now(timezone.utc)
    target = data.get('meta', {}).get('dailyWordTarget', 0) if daily_target is None else daily_target
    if type(target) is not int or not 0 <= target <= MAX_DAILY_WORD_TARGET:
        raise ValueError(f'每日备词目标必须是 0～{MAX_DAILY_WORD_TARGET} 的整数，停止补词。')
    if target:
        return fill_daily_target(data, pending, state, progress, at, target)
    words = data['words']
    known_ids = {w['id'] for w in words}
    known_words = {w['word'].lower() for w in words}
    # 页面可能为未学词预建 stage=new 的记录；只有真实开始过才算已学。
    started = {i for i, p in progress['words'].items()
               if p.get('stage', 'new') != 'new' or p.get('introducedAt', 0) or p.get('correct', 0) or p.get('wrong', 0)}
    rejected = set(ids(state.get('rejected', []), '历史拒绝')) | set(progress['cet']['rejected'])
    state['rejected'] = sorted(rejected)
    approved = progress['cet']['approved']
    fresh = sum(w['id'] not in started for w in words)
    limit, reserve, reason = supply_limits(words, progress, at, min_fresh)
    left, used = quota_left(state, at, limit)
    room = max(0, reserve - fresh)
    print(f'词库 {len(words)}，未开始 {fresh}/{reserve}；48 小时已入库 {used}，当前额度 {limit}，剩 {left}；{reason}')
    by_id = {w['id']: w for w in pending}
    candidates = [by_id[i] for i in dict.fromkeys(approved)
                  if i in by_id and i not in rejected and i not in known_ids and by_id[i]['word'].lower() not in known_words]
    # 未通过新门槛的旧候选保留，不能把用户已批准的词悄悄换成别的词。
    valid = [w for w in candidates if eligible(w)]
    invalid = len(candidates) - len(valid)
    if invalid:
        print(f'有 {invalid} 个旧候选资料不完整，保留原候选和决定，待补齐资料后入库。')
    take = valid[:min(left, room)]
    added = []
    for item in take:
        if item['id'] in known_ids or item['word'].lower() in known_words:
            continue
        add_candidate(words, state, item, at.astimezone())
        known_ids.add(item['id']); known_words.add(item['word'].lower())
        added.append(item['word'])
        print(f"入库：{item['word']} {item['pos']} {item['meaning']}")
    if added:
        words.sort(key=lambda w: w['word'].lower())
        data.setdefault('meta', {})['updated'] = at.astimezone().date().isoformat()
    pending = [w for w in pending if w['id'] not in rejected and w['id'] not in known_ids and w['word'].lower() not in known_words]
    fresh += len(added)
    if len(valid) > len(added):
        print(f'还有 {len(valid)-len(added)} 个已批准词等待配额/储备空间。')
    # 同批部分批准/拒绝后，补到 10 个供选择；已批准但未入库的候选原样保留。
    if (fresh < reserve or force) and len(pending) < batch_size:
        excluded_ids = known_ids | rejected | {w['id'] for w in pending}
        pending_words = {w['word'].lower() for w in pending}
        for _, _, item in build_scored_candidates():
            if len(pending) >= batch_size:
                break
            if item['id'] not in excluded_ids and item['word'].lower() not in known_words | pending_words:
                pending.append(item); excluded_ids.add(item['id']); pending_words.add(item['word'].lower())
                print(f"新候选：{item['word']} {item['pos']} {item['meaning']}")
    return pending, added


def main() -> None:
    global ROOT, WORDS_FILE, PENDING_FILE, STATE_FILE, CACHE_DIR, DATA_REPO
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--data-repository', default=DATA_REPO, help='目标私有数据仓库 owner/name；与 --repo 的 origin 必须一致')
    ap.add_argument('--repo', type=Path, default=ROOT, help='词库工作副本（定时任务使用干净的 main）')
    ap.add_argument('--dry-run', action='store_true', help='只预演，不拉取词库、不改数据、不提交；可更新下载缓存')
    ap.add_argument('--no-commit', action='store_true', help='只写本地文件，不拉取、提交或推送')
    ap.add_argument('--force', action='store_true', help='强制准备候选，仍保留所有入库限制')
    ap.add_argument('--daily-target', type=int, default=os.environ.get('WORDDRILL_CET_DAILY_TARGET'),
                    help='脚本独立的每日备词目标，以不同词计数。0 使用候选确认模式。')
    ap.add_argument('--min-fresh', type=int, default=MIN_FRESH)
    ap.add_argument('--batch-size', type=int, default=BATCH_SIZE)
    src = ap.add_mutually_exclusive_group()
    src.add_argument('--progress-repo', type=Path, help='用只读部署密钥获取私有进度仓库最新 main，无需个人 token')
    src.add_argument('--progress-file', help='使用本地完整进度，不访问私有仓库')
    src.add_argument('--decisions-file', help='兼容本地 {approved:[], rejected:[]}，未学词数按全新存档计算')
    args = ap.parse_args()
    if args.daily_target is not None and not 0 <= args.daily_target <= MAX_DAILY_WORD_TARGET:
        ap.error(f'--daily-target 必须在 0～{MAX_DAILY_WORD_TARGET} 内。')
    if args.min_fresh < 1 or not 1 <= args.batch_size <= 50:
        ap.error('min-fresh 必须为正数，batch-size 必须在 1～50 内。')
    if (args.progress_file or args.decisions_file) and not (args.dry_run or args.no_commit):
        ap.error('本地进度只用于预演/本地写入，必须配 --dry-run 或 --no-commit。')
    if not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', args.data_repository):
        ap.error('data-repository 必须是 owner/name')
    DATA_REPO = args.data_repository
    ROOT = args.repo.expanduser().resolve()
    WORDS_FILE, PENDING_FILE, STATE_FILE, CACHE_DIR = (ROOT / p for p in ('data/words.json', 'data/cet-pending.json', 'scripts/cet-state.json', 'scripts/.cache-cet'))
    if not args.dry_run and not args.no_commit:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        run_lock = (CACHE_DIR / 'run.lock').open('a')
        try:
            fcntl.flock(run_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print('已有补词脚本在运行，本次跳过。')
            return
        sync_repo()
    data = load_json(WORDS_FILE)
    state = load_json(STATE_FILE, {'added': [], 'rejected': []})
    pending_data = load_json(PENDING_FILE, {'words': []})
    if not isinstance(data.get('words'), list) or not isinstance(pending_data.get('words'), list):
        raise ValueError('词库或候选格式错误，停止补词。')
    originals = [json.dumps(v, sort_keys=True, ensure_ascii=False) for v in (data, pending_data.get('words', []), state)]
    pending, added = plan_update(data, pending_data['words'], state, load_progress(args),
                                args.min_fresh, args.batch_size, args.force, daily_target=args.daily_target)
    values = [data, pending, state]
    changed = [json.dumps(v, sort_keys=True, ensure_ascii=False) != old for v, old in zip(values, originals)]
    if args.dry_run:
        print('--dry-run：预演完成，未改词库/候选/配额历史，未提交。')
        return
    if not any(changed):
        print('没有需要提交的改动。')
        return
    # 所有读取/筛选完成后才写文件；无变更不改 updated，也不制造空提交。
    for path, value, differs in zip((WORDS_FILE, PENDING_FILE, STATE_FILE), values, changed):
        if differs:
            if path == PENDING_FILE:
                value = {'updated': datetime.now().astimezone().date().isoformat(), 'words': value}
            tmp = path.with_suffix(path.suffix + '.tmp')
            try:
                tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
                tmp.replace(path)
            finally:
                tmp.unlink(missing_ok=True)
    if args.no_commit:
        print('--no-commit：已写本地文件，未提交或推送。')
        return
    git('add', 'data/words.json', 'data/cet-pending.json', 'scripts/cet-state.json')
    git('commit', '-q', '-m', f"chore(dict): 四六级补词入库 {len(added)} 个、候选 {len(pending)} 个")
    # 数据与进度共仓后，手机可能在补词提交期间更新进度；仅对此类无数据冲突的前进重试一次。
    pushed = subprocess.run(['git', '-C', str(ROOT), 'push', '-q', 'origin', 'HEAD:main'], capture_output=True, text=True)
    if pushed.returncode:
        if not re.search(r'fetch first|non-fast-forward', pushed.stderr, re.I):
            sys.exit('推送失败，已保留本地补词提交：' + pushed.stderr[:200])
        git('fetch', '-q', 'origin', 'main')
        incoming = set(git('diff', '--name-only', 'HEAD...origin/main').splitlines())
        if not incoming <= {'progress.json', 'README.md', 'README.en.md'}:
            sys.exit('远端词库也有变化，保留本地提交，停止自动合并。')
        git('rebase', 'origin/main')
        git('push', '-q', 'origin', 'HEAD:main')
    print('已提交并推送词库数据。')


if __name__ == '__main__':
    main()
