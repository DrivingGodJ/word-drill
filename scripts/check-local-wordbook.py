#!/usr/bin/env python3
"""校验并可选包装 WordDrill 本地词库导入文件（format: worddrill-wordbook）。"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ALLOWED_TAGS = {'拼写', '只认'}
POS_PREFIX_RE = re.compile(r'^(?:[a-z]{1,4}\.(?:\s*/\s*[a-z]{1,4}\.)*)\s+', re.IGNORECASE)


def has_chinese(text: str) -> bool:
    return bool(re.search(r'[\u4e00-\u9fff]', text or ''))


def is_valid_fill_example(example: str, word: str) -> bool:
    """对齐 app.js 中的 hasFillExample 规则，并叠加通用句子规范检查。"""
    if not example or not word:
        return False
    ex = example.strip()
    if not (len(ex.split()) >= 5 and len(ex) <= 240):
        return False
    if not re.search(r'[.!?]["”’\']?$', ex):
        return False
    if re.search(r'…|\.{3}|_|<[^>]+>', ex):
        return False
    return bool(re.search(rf'\b{re.escape(word)}\b', ex, re.IGNORECASE))


def load_json_strict(path: Path) -> object:
    try:
        raw = path.read_text(encoding='utf-8')
    except UnicodeDecodeError as exc:
        raise ValueError(f'{path}: 不是合法的 UTF-8 文本 ({exc})') from exc
    if raw.startswith('\ufeff'):
        raise ValueError(f'{path}: 检测到 UTF-8 BOM，请改用无 BOM 的 UTF-8 保存')
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(
            f'{path}: JSON 语法不完整或有错误（第 {exc.lineno} 行第 {exc.colno} 列: {exc.msg}）。'
            ' 若由 AI 生成，请检查文件是否被截断、缺少结尾 `]}`。'
        ) from exc


def validate_words(words: object, label: str) -> tuple[list[str], list[str], int, int]:
    errors: list[str] = []
    warnings: list[str] = []
    if not isinstance(words, list) or not words:
        errors.append(f'{label}: words 必须为非空数组')
        return errors, warnings, 0, 0

    seen_ids: set[str] = set()
    fill_ok = 0
    slash_phonetic = 0
    pos_in_meaning = 0
    for idx, w in enumerate(words):
        if not isinstance(w, dict):
            errors.append(f'{label}[{idx}]: 词条必须为 JSON 对象')
            continue
        wid = w.get('id')
        word = w.get('word')
        meaning = w.get('meaning')
        tags = w.get('tags')

        if not isinstance(wid, str) or not wid.strip():
            errors.append(f'{label}[{idx}]: 缺少非空字符串 id')
        elif wid in seen_ids:
            errors.append(f'{label}[{idx}]: 重复词条 id={wid!r}')
        else:
            seen_ids.add(wid)

        if not isinstance(word, str) or not word.strip():
            errors.append(f'{label}[{idx}] ({wid}): 缺少非空字符串 word')
        if not isinstance(meaning, str) or not meaning.strip():
            errors.append(f'{label}[{idx}] ({wid}): 缺少非空字符串 meaning')
        elif not has_chinese(meaning):
            warnings.append(f'{label}[{idx}] ({wid}): meaning 未包含中文释义')

        if isinstance(meaning, str) and isinstance(w.get('pos'), str) and w.get('pos', '').strip():
            if POS_PREFIX_RE.match(meaning.strip()):
                pos_in_meaning += 1

        if not isinstance(tags, list) or not tags or not set(tags).issubset(ALLOWED_TAGS):
            errors.append(
                f"{label}[{idx}] ({wid}): tags 必须严格为 ['拼写'] 或 ['只认']，实际为 {tags!r}（不可写 '认读'）"
            )

        if 'difficulty' in w:
            d = w['difficulty']
            if not (isinstance(d, int) and not isinstance(d, bool) and 1 <= d <= 5):
                errors.append(f'{label}[{idx}] ({wid}): difficulty 须为 1–5 整数，实际为 {d!r}')
        if 'freq' in w:
            fr = w['freq']
            if not (isinstance(fr, int) and not isinstance(fr, bool) and fr > 0):
                errors.append(f'{label}[{idx}] ({wid}): freq 须为正整数，实际为 {fr!r}')

        phonetic = w.get('phonetic')
        if isinstance(phonetic, str) and (phonetic.strip().startswith('/') or phonetic.strip().endswith('/')):
            slash_phonetic += 1

        if isinstance(word, str) and is_valid_fill_example(w.get('example', ''), word) and has_chinese(w.get('exampleZh', '')):
            fill_ok += 1

    if slash_phonetic:
        warnings.append(f'{slash_phonetic} 个词条的 phonetic 带有外层 "/"，WordDrill 展示时会自动加斜杠，建议去掉')
    if pos_in_meaning:
        warnings.append(f'{pos_in_meaning} 个词条的 meaning 开头重复了词性缩写（已单独提供 pos 字段，建议去掉避免重复显示）')

    return errors, warnings, fill_ok, len(words)


def validate_bundle(path: Path) -> int:
    try:
        data = load_json_strict(path)
    except ValueError as exc:
        print(f'ERROR: {exc}', file=sys.stderr)
        return 1

    if not isinstance(data, dict):
        print(f'ERROR: {path}: 顶层必须是 JSON 对象', file=sys.stderr)
        return 1

    if data.get('format') != 'worddrill-wordbook':
        if isinstance(data.get('words'), list):
            print(
                f'ERROR: {path}: 这是词表数据格式（含 meta/words），不是 WordDrill 本地词库导入包。\n'
                f'请运行以下命令包装后再导入：\n'
                f'  python3 scripts/check-local-wordbook.py --wrap "{path}" -o "{path.with_suffix(".wordbook.json")}"',
                file=sys.stderr,
            )
        else:
            print(f'ERROR: {path}: format 必须为 "worddrill-wordbook"，实际为 {data.get("format")!r}', file=sys.stderr)
        return 1

    vocab = data.get('vocabulary')
    if not isinstance(vocab, dict):
        print(f'ERROR: {path}: 缺少 vocabulary 对象', file=sys.stderr)
        return 1

    errors, warnings, fill_ok, total = validate_words(vocab.get('words'), f'{path.name} vocabulary.words')
    meta_count = (vocab.get('meta') or {}).get('count')
    if meta_count is not None and total and meta_count != total:
        warnings.append(f'vocabulary.meta.count={meta_count} 与实际词数 {total} 不一致')

    prog = data.get('progress')
    if prog is not None and not isinstance(prog, dict):
        errors.append('progress 字段若存在，必须为 JSON 对象（例如 {"version": 6, "words": {}}）')

    for w in warnings:
        print(f'WARN: {w}', file=sys.stderr)
    if errors:
        print(f'\n校验失败（共 {len(errors)} 项）：', file=sys.stderr)
        for e in errors[:30]:
            print(f'  - {e}', file=sys.stderr)
        return 1

    pct = fill_ok * 100.0 / total if total else 0.0
    print(f'OK {path.name}: {total} words | fill-ready={pct:.1f}% | format=worddrill-wordbook')
    return 0


def wrap_wordlist(src: Path, dst: Path, name_override: str | None) -> int:
    try:
        data = load_json_strict(src)
    except ValueError as exc:
        print(f'ERROR: {exc}', file=sys.stderr)
        return 1

    if not isinstance(data, dict):
        print(f'ERROR: {src}: 顶层必须是 JSON 对象', file=sys.stderr)
        return 1

    if data.get('format') == 'worddrill-wordbook':
        vocab = data.get('vocabulary') if isinstance(data.get('vocabulary'), dict) else {}
        words = vocab.get('words')
        meta = dict(vocab.get('meta') or {})
        distractors = vocab.get('distractors') if isinstance(vocab.get('distractors'), list) else []
        progress = data.get('progress') if isinstance(data.get('progress'), dict) else {'version': 6, 'words': {}}
        book_info = dict(data.get('book') or {})
    else:
        words = data.get('words')
        meta = dict(data.get('meta') or {})
        distractors = data.get('distractors') if isinstance(data.get('distractors'), list) else []
        progress = {'version': 6, 'words': {}}
        book_info = {}

    errors, warnings, fill_ok, total = validate_words(words, src.name)
    for w in warnings:
        print(f'WARN: {w}', file=sys.stderr)
    if errors:
        print(f'\n源文件未通过校验，已取消包装（共 {len(errors)} 项）：', file=sys.stderr)
        for e in errors[:30]:
            print(f'  - {e}', file=sys.stderr)
        return 1

    name = (name_override or book_info.get('name') or meta.get('name') or src.stem).strip()
    today = datetime.now(timezone.utc).strftime('%Y-%m-%d')
    meta['name'] = name
    meta.setdefault('updated', today)
    meta['count'] = total

    sources = book_info.get('sources')
    if not isinstance(sources, list) or not sources:
        src_label = meta.get('shortName') or meta.get('source') or name
        sources = [str(src_label)]

    bundle = {
        'format': 'worddrill-wordbook',
        'version': 1,
        'book': {
            'name': name,
            'type': 'local',
            'sources': sources,
        },
        'vocabulary': {
            'meta': meta,
            'words': words,
            'distractors': distractors,
        },
        'progress': progress,
    }
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(json.dumps(bundle, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    pct = fill_ok * 100.0 / total if total else 0.0
    print(f'Wrapped {total} words -> {dst} (fill-ready={pct:.1f}%)')
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description='校验或包装 WordDrill 本地词库导入 JSON')
    parser.add_argument('file', type=Path, help='待校验的本地词库 JSON，或配合 --wrap 使用的词表 JSON')
    parser.add_argument('--wrap', action='store_true', help='将 {meta, words} 词表包装为 worddrill-wordbook 导入文件')
    parser.add_argument('-o', '--output', type=Path, help='--wrap 模式下输出的本地词库文件路径')
    parser.add_argument('--name', help='--wrap 模式下指定导入后的词库名称')
    args = parser.parse_args()

    if not args.file.exists():
        print(f'ERROR: 文件不存在: {args.file}', file=sys.stderr)
        return 1

    if args.wrap:
        out = args.output or args.file.with_suffix('.wordbook.json')
        return wrap_wordlist(args.file, out, args.name)
    return validate_bundle(args.file)


if __name__ == '__main__':
    raise SystemExit(main())
