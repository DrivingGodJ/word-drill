#!/usr/bin/env python3
"""Run: python3 scripts/check-cet.py (offline, no private reads, no Git writes)."""
import contextlib
import copy
import base64
import hashlib
import importlib.util
import io
import json
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

s = importlib.util.spec_from_file_location('cet', Path(__file__).with_name('add-cet-words.py'))
cet = importlib.util.module_from_spec(s)
s.loader.exec_module(cet)
# Servers need no personal token or gh installation for public dictionary data.
with patch.object(cet.shutil, 'which', return_value=None), patch.object(
        cet.urllib.request, 'urlopen', return_value=io.BytesIO(b'{"public": true}')) as request:
    assert json.loads(cet.gh('repos/kajweb/dict/contents/book')) == {'public': True}
    assert request.call_args.args[0].full_url == 'https://api.github.com/repos/kajweb/dict/contents/book'
with patch.object(cet.shutil, 'which', return_value=None), patch.object(
        cet.urllib.request, 'urlopen', side_effect=cet.urllib.error.HTTPError('url', 404, 'missing', {}, None)):
    assert cet.gh('missing', allow_404=True) == ''
    try:
        cet.gh('missing')
        assert False, 'unexpected HTTP failures must stop'
    except SystemExit:
        pass

# The read-only progress source fetches before reading; errors cannot use stale data.
args = SimpleNamespace(progress_repo=Path('/private/progress.git'), progress_file=None, decisions_file=None)
calls = []
def progress_git(*command, repo=None):
    calls.append((command, repo))
    if command[0] == 'remote': return 'git@github.com:DrivingGodJ/worddrill-data.git\n'
    if command[0] == 'fetch': return ''
    if command == ('show', 'FETCH_HEAD:progress.json'):
        return json.dumps({'words': {'kept': {'stage': 'write', 'correct': 12}}, 'cet': {'approved': ['next']}})
    raise AssertionError(command)
with patch.object(cet, 'git', side_effect=progress_git), patch.object(
        cet, 'gh', side_effect=AssertionError('progress must use its read-only Git key')):
    progress = cet.load_progress(args)
    assert progress['words'] == {'kept': {'stage': 'write', 'correct': 12}}
    assert [c[0][0] for c in calls] == ['remote', 'fetch', 'show']
    assert all(repo == args.progress_repo.resolve() for _, repo in calls)
for results in [['git@github.com:other/repo.git'],
                ['git@github.com:DrivingGodJ/worddrill-data.git', SystemExit('network failed')]]:
    with patch.object(cet, 'git', side_effect=results) as mocked:
        try:
            cet.load_progress(args)
            assert False, 'wrong origins and fetch failures must stop'
        except SystemExit:
            assert not any(c.args[0] == 'show' for c in mocked.call_args_list)

with tempfile.TemporaryDirectory() as folder:
    raw = b'book fixture'
    sha = hashlib.sha1(f'blob {len(raw)}\0'.encode() + raw).hexdigest()
    index = [{'name': '1_CET4_1.zip', 'sha': sha}]
    with patch.object(cet, 'CACHE_DIR', Path(folder)), patch.object(cet, 'book_index', return_value=index), patch.object(
            cet, 'gh', return_value=json.dumps({'content': base64.b64encode(raw).decode()})) as api:
        assert cet.download_books(r'.*')[0].read_bytes() == raw
        assert api.call_args.args == (f'repos/kajweb/dict/git/blobs/{sha}',)
        cet.download_books(r'.*')
        assert api.call_count == 1, 'verified cached books need no download'
    with patch.object(cet, 'CACHE_DIR', Path(folder)), patch.object(cet, 'book_index', return_value=index), patch.object(
            cet, 'gh', return_value=json.dumps({'content': base64.b64encode(b'wrong').decode()})):
        (Path(folder)/index[0]['name']).write_bytes(b'old invalid cache')
        try:
            cet.download_books(r'.*')
            assert False, 'a mismatched blob must never replace the cache'
        except SystemExit:
            assert (Path(folder)/index[0]['name']).read_bytes() == b'old invalid cache'
at = datetime(2026, 10, 8, 4, tzinfo=timezone.utc)
item = {'id': 'proficient', 'word': 'proficient', 'pos': 'adj.', 'meaning': '熟练的',
        'example': 'He is a proficient typist who rarely makes mistakes.', 'exampleZh': '他是一名熟练的打字员，很少出错。',
        'collocations': ['proficient in English'], 'tags': ['CET6'], 'selection': {'version': 2, 'examSources': ['CET6 · 2016.6']}}
# Avoid network even when the planner tries to refill the candidate reserve.
build_scored_candidates = cet.build_scored_candidates
cet.build_scored_candidates = lambda: []
cet.upgrade_pending = lambda words: None

assert cet.complete_sentence(item['example'], item['word'])
assert not cet.complete_sentence('a proficient typist', 'proficient')
assert not cet.complete_sentence('...He is a proficient typist...', 'proficient')
assert not cet.complete_sentence('A carpet arrived at the house.', 'car')
assert cet.difficulty_score('unknown', 'CET6', {}) < cet.difficulty_score('rare', 'CET6', {'rare': 30000})
assert cet.difficulty_score('widely', 'CET6', {'widely': 13000, 'wide': 2000}) < cet.MIN_DIFFICULTY
raw = {'headWord': 'advisable', 'bookId': 'CET4_2', 'content': {'word': {'content': {
    'sentence': {'sentences': [{'sContent': 'It is advisable to leave early.', 'sCn': '早点离开是明智的。'}]},
    'trans': [{'pos': 'n', 'tranCn': '明智的'}],
    'realExamSentence': {'sentences': [{'sContent': 'It is advisable to leave early.', 'sourceInfo': {'level': 'CET4', 'year': '2016.6'}}]}
}}}}
better = copy.deepcopy(raw); better['bookId'] = 'CET4_3'
better['content']['word']['content']['trans'] = [{'pos': 'adj', 'tranCn': '明智的', 'tranOther': 'wise'}]
assert cet.source_item('advisable', [('CET4', raw), ('CET4', better)])['pos'] == 'adj.'
assert cet.source_item('advisable', [('CET4', raw), ('CET4', better)])['tags'] == ['拼写']
assert cet.to_worddrill_entry(raw, 'CET6')['tags'] == ['只认']

# A depleted high-difficulty pool can fall back to qualifying medium words.
medium = copy.deepcopy(better)
medium['headWord'] = 'reasonable'
for key in ('sentence', 'realExamSentence'):
    sentence = cet.content(medium)[key]['sentences'][0]
    sentence['sContent'] = sentence['sContent'].replace('advisable', 'reasonable')
no_exam = copy.deepcopy(medium)
cet.content(no_exam).pop('realExamSentence')
with patch.object(cet, 'download_books', return_value=[]), patch.object(cet, 'load_freq_ranks', return_value={
        'advisable': 26000, 'reasonable': 15000, 'common': 5000, 'unverified': 15000}), patch.object(cet, 'cet_entries', return_value={
        'reasonable': [('CET4', medium)], 'advisable': [('CET4', better)],
        'common': [('CET4', medium)], 'unverified': [('CET4', no_exam)]}):
    pool = build_scored_candidates()
    assert [row[2]['word'] for row in pool] == ['advisable', 'reasonable']
    data, state = {'meta': {'dailyWordTarget': 2}, 'words': [copy.deepcopy(pool[0][2])]}, {'added': []}
    progress = {'words': {}, 'cet': {'approved': [], 'rejected': []}}
    with patch.object(cet, 'build_scored_candidates', return_value=pool):
        assert cet.plan_update(data, [], state, progress, at=at)[1] == ['reasonable']
    assert data['words'][1]['tags'] == ['拼写'] and state['added'][0]['level'] == 'CET4'

assert cet.exam_sources([{'content': {'word': {'content': {'realExamSentence': {'sentences': [
    {'sContent': 'He is proficient.', 'sourceInfo': {'level': 'CET6', 'year': '2016.6', 'paper': '第二套'}},
    {'sContent': 'A proficient worker.', 'sourceInfo': {'level': 'CET6', 'year': '2016.6', 'paper': '第二套'}}
]}}}}}], 'proficient') == ['CET6 · 2016.6 · 第二套']
assert cet.quota_left({'added': [{'at': (at - timedelta(hours=48)).isoformat()}]}, at) == (7, 0)
assert cet.quota_left({'added': [{'at': (at - timedelta(hours=47)).isoformat()}] * 7}, at) == (0, 7)
try:
    cet.quota_left({'added': [{'at': '2026-10-08T04:00:00'}]}, at)
    assert False, 'naive history timestamps must stop'
except ValueError:
    pass

# Flexible supply: default while legacy timestamps are missing, grow with observed pace,
# shrink with slow consumption, pause for stale reviews/inactivity, respect manual limits.
def pace(count, spread):
    words = [{'id': f'w{i}', 'word': f'w{i}'} for i in range(count)]
    records = {w['id']: {'stage': 'recognize', 'introducedAt': (at - timedelta(days=i % spread)).timestamp()*1000,
                         'lastSeen': at.timestamp()*1000, 'due': (at + timedelta(days=1)).timestamp()*1000}
               for i,w in enumerate(words)}
    return words, {'words': records, 'cet': {'approved': [], 'rejected': []}}
words, fast = pace(21, 3)
assert cet.supply_limits(words, fast, at)[:2] == (14, 15)
assert cet.quota_left({'added': [{'at': at.isoformat()}]*8}, at, 14) == (6, 8)
words, slow = pace(6, 6)
assert cet.supply_limits(words, slow, at)[:2] == (3, 5)
slow['settings'] = {'newLimit': 1}
assert cet.supply_limits(words, slow, at)[0] == 2
words, late = pace(30, 3)
for p in list(late['words'].values())[:10]: p['due'] = (at - timedelta(days=2)).timestamp()*1000
assert cet.supply_limits(words, late, at)[0] == 0
words, legacy = pace(6, 3)
for p in legacy['words'].values(): p.pop('introducedAt')
assert cet.supply_limits(words, legacy, at)[0] == 7
for p in legacy['words'].values(): p['lastSeen'] = (at-timedelta(days=8)).timestamp()*1000
assert cet.supply_limits(words, legacy, at)[0] == 0
assert cet.quota_left({'added': [{'at': at.isoformat()}]*8}, at, 3) == (0, 8)

with contextlib.redirect_stdout(io.StringIO()):
    # Approval deduplication; rejection wins across devices; progress remains byte-equivalent.
    progress = {'words': {}, 'cet': {'approved': ['proficient', 'proficient'], 'rejected': []}}
    old = copy.deepcopy(progress)
    data, state = {'words': []}, {'added': [], 'rejected': []}
    pending, added = cet.plan_update(data, [copy.deepcopy(item)], state, progress, at=at)
    assert added == ['proficient'] and not pending and len(state['added']) == 1 and progress == old
    assert cet.plan_update(data, [], state, progress, at=at)[1] == []
    data, state = {'words': []}, {'added': [], 'rejected': []}
    rejected_progress = {'words': {}, 'cet': {'approved': ['proficient'], 'rejected': ['proficient']}}
    assert cet.plan_update(data, [copy.deepcopy(item)], state, rejected_progress, at=at) == ([], [])
    assert state['rejected'] == ['proficient'] and data['words'] == []
    # Quota-blocked approved words remain available; history is never trimmed.
    state = {'added': [{'at': at.isoformat(), 'word': f'old{i}'} for i in range(7)], 'rejected': []}
    before = copy.deepcopy(state)
    pending, added = cet.plan_update({'words': []}, [copy.deepcopy(item)], state, progress, at=at)
    assert not added and pending == [item] and state == before
    # stage=new records are still unstarted; force cannot bypass the reserve cap.
    data = {'words': [{'id': f'fresh{i}', 'word': f'fresh{i}'} for i in range(15)]}
    p = {'words': {w['id']: {'stage': 'new'} for w in data['words']}, 'cet': progress['cet']}
    assert cet.plan_update(data, [copy.deepcopy(item)], {'added': [], 'rejected': []}, p, force=True, at=at)[1] == []
    # Broken legacy candidates and decisions are preserved, not silently discarded or admitted.
    broken = copy.deepcopy(item); broken['example'] = 'a proficient typist'
    assert cet.plan_update({'words': []}, [broken], {'added': [], 'rejected': []}, progress, at=at) == ([broken], [])
    # Dry-run and no-op leave all files untouched, including timestamps; no Git/gh calls.
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        (root/'data').mkdir(); (root/'scripts').mkdir()
        values = {'data/words.json': {'words': []}, 'data/cet-pending.json': {'updated': 'old', 'words': [item]},
                  'scripts/cet-state.json': {'added': [], 'rejected': []}, 'progress.json': progress}
        for name, value in values.items(): (root/name).write_text(json.dumps(value))
        before = {name: (root/name).read_bytes() for name in values}
        cet.gh = cet.git = lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError('no remote/Git operations'))
        sys.argv = ['check', '--repo', str(root), '--dry-run', '--progress-file', str(root/'progress.json')]
        cet.main()
        assert {name: (root/name).read_bytes() for name in values} == before
        values['progress.json']['cet']['approved'] = []
        (root/'progress.json').write_text(json.dumps(values['progress.json']))
        before = {name: ((root/name).read_bytes(), (root/name).stat().st_mtime_ns) for name in values}
        sys.argv = ['check', '--repo', str(root), '--no-commit', '--progress-file', str(root/'progress.json')]
        cet.main()
        assert {name: ((root/name).read_bytes(), (root/name).stat().st_mtime_ns) for name in values} == before
        (root/'progress.json').write_text('{broken')
        try:
            cet.main()
            assert False, 'broken progress must stop'
        except json.JSONDecodeError:
            pass
        for name in values:
            if name != 'progress.json': assert (root/name).read_bytes() == before[name][0]
# Daily coverage counts distinct words at Shanghai midnight; ignores future reviews/orphan IDs.
with contextlib.redirect_stdout(io.StringIO()):
    words = [{'id': f'd{i}', 'word': f'd{i}', 'tags': ['CET4']} for i in range(60)]
    progress = {'words': {}, 'cet': {'approved': [], 'rejected': ['candidate0']}}
    for i in range(30):
        progress['words'][f'd{i}'] = {'stage': 'recognize', 'due': at.timestamp()*1000 - 1}
    for i in range(10):
        progress['words'][f'd{i}'].update(lastSeen=at.timestamp()*1000)
    for i in range(30, 40):
        progress['words'][f'd{i}'] = {'stage': 'recognize', 'due': (at+timedelta(days=1)).timestamp()*1000}
    progress['words']['orphan'] = {'stage': 'recognize', 'due': 0}
    assert cet.daily_capacity(words, progress, at) == {'seen': 10, 'due': 20, 'fresh': 20}
    pool = []
    for i in range(40):
        candidate = copy.deepcopy(item)
        candidate.update(id=f'candidate{i}', word=f'candidate{i}', example=f'The candidate{i} was selected by the committee.')
        pool.append((3, 8, candidate))
    # 48-hour history no longer blocks the explicitly configured daily target.
    state = {'added': [{'at': at.isoformat(), 'word': 'old'}]*14, 'rejected': []}
    data = {'meta': {'dailyWordTarget': 80}, 'words': words}
    original_words, original_progress = copy.deepcopy(words), copy.deepcopy(progress)
    with patch.object(cet, 'build_scored_candidates', return_value=pool):
        pending, added = cet.plan_update(data, [], state, progress, at=at)
    assert len(added) == 30 and 'candidate0' not in added
    assert {tuple(w['tags']) for w in data['words'] if w['word'] in added} == {('只认',)}
    assert {record['level'] for record in state['added'][14:]} == {'CET6'}
    assert sum(cet.daily_capacity(data['words'], progress, at).values()) == 80
    assert progress == original_progress
    assert all(w in data['words'] for w in original_words)
    assert len(state['added']) == 44, 'preserve all earlier ingestion history'
    before = copy.deepcopy((data, state))
    with patch.object(cet, 'build_scored_candidates', side_effect=AssertionError('no source needed')):
        assert cet.plan_update(data, pending, state, progress, at=at)[1] == []
    assert (data, state) == before, 'same-day rerun is a no-op'
    # Enough reviews need no new words; failed/stale reads are already checked above.
    enough = {'meta': {'dailyWordTarget': 20}, 'words': original_words}
    assert cet.plan_update(enough, [], {'added': []}, progress, at=at)[1] == []
    # Exhaustion and duplicate candidates never invent filler or count duplicates.
    data = {'meta': {'dailyWordTarget': 80}, 'words': []}
    with patch.object(cet, 'build_scored_candidates', return_value=[pool[1], pool[1]]):
        assert len(cet.plan_update(data, [], {'added': []}, progress, at=at)[1]) == 1
    boundary = datetime(2026, 10, 8, 16, tzinfo=timezone.utc)
    progress = {'words': {'x': {'stage': 'recognize', 'lastSeen': boundary.timestamp()*1000 - 1,
                               'due': (boundary+timedelta(days=1)).timestamp()*1000}}}
    assert cet.daily_capacity([{'id': 'x'}], progress, boundary)['seen'] == 0
    progress['words']['x']['lastSeen'] += 1
    assert cet.daily_capacity([{'id': 'x'}], progress, boundary)['seen'] == 1
    # Recognition-only mastery newly requiring spelling is available now, like progressOf in JS.
    progress['words']['x'] = {'stage': 'mastered', 'masteredBy': 'recognize', 'due': (at+timedelta(days=1)).timestamp()*1000}
    assert cet.daily_capacity([{'id': 'x', 'tags': ['拼写']}], progress, at)['due'] == 1
    assert cet.daily_capacity([{'id': 'x', 'tags': ['只认']}], progress, at)['due'] == 0
    progress['settings'] = {'spelling': 'off'}
    assert cet.daily_capacity([{'id': 'x', 'tags': ['拼写']}], progress, at)['due'] == 0
    progress['settings'] = {'spelling': 'all'}
    assert cet.daily_capacity([{'id': 'x', 'tags': ['只认']}], progress, at)['due'] == 1

# Manual entry paths override a CET6 label without replacing the existing word/ID.
with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stdout(io.StringIO()):
    root = Path(folder)
    original = dict(item)
    original['custom'] = 'keep'
    data_file = root/'words.json'
    data_file.write_text(json.dumps({'words': [original]}))
    entries = root/'entries.json'
    entries.write_text(json.dumps([{'word': 'proficient', 'meaning': 'do not overwrite'},
                                  {'word': 'extra', 'meaning': '额外词', 'tags': ['CET6']}]))
    spec = importlib.util.spec_from_file_location('manual', Path(__file__).with_name('add-words.py'))
    manual = importlib.util.module_from_spec(spec); spec.loader.exec_module(manual)
    manual.WORDS_FILE, manual.POOL_FILE, manual.ROOT = data_file, root/'no-pool.json', root
    manual.git = lambda *args: (_ for _ in ()).throw(AssertionError('no Git operations'))
    before = data_file.read_bytes()
    sys.argv = ['check', '--json-file', str(entries), '--dry-run']
    manual.main()
    assert data_file.read_bytes() == before
    sys.argv = ['check', '--json-file', str(entries), '--no-commit']
    manual.main()
    records = {w['id']: w for w in json.loads(data_file.read_text())['words']}
    for wid in ('proficient', 'extra'): assert records[wid]['tags'] == ['拼写']
    assert {k: v for k,v in records['proficient'].items() if k != 'tags'} == {k: v for k,v in original.items() if k != 'tags'}
    before = data_file.read_bytes()
    manual.main()
    assert data_file.read_bytes() == before, 'repeating a manual add is a no-op'
    spec = importlib.util.spec_from_file_location('flowus', Path(__file__).with_name('sync-from-flowus.py'))
    flowus = importlib.util.module_from_spec(spec); spec.loader.exec_module(flowus)
    existing = copy.deepcopy([original])
    merged, added, updated, blank = flowus.merge(existing, [{'id': 'proficient', 'word': 'proficient', 'meaning': item['meaning']}])
    assert added == [] and updated == ['proficient'] and merged[0]['tags'] == ['拼写']
    assert merged[0]['custom'] == 'keep' and merged[0]['example'] == original['example']
print('CET checks passed: adaptive supply, 48h quota, approval/rejection, reserve, replay, dry-run, no-op, bad progress, manual-word priority.')

# Exercise a real same-repository progress race: only data files may be rebased/pushed.
import subprocess
with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stdout(io.StringIO()):
    base = Path(folder); origin = base/'cloud.git'; worker = base/'worker'; phone = base/'phone'
    def command(*args):
        return subprocess.check_output(['git', *map(str, args)], stderr=subprocess.DEVNULL, text=True)
    command('init', '--bare', '--initial-branch=main', origin)
    command('clone', origin, worker)
    for key, value in [('user.name', 'Fixture'), ('user.email', 'fixture@example.invalid')]:
        command('-C', worker, 'config', key, value)
    (worker/'data').mkdir(); (worker/'scripts').mkdir()
    for name, value in {'data/words.json': {'meta': {'dailyWordTarget': 1}, 'words': []},
                        'data/cet-pending.json': {'words': [item]}, 'scripts/cet-state.json': {'added': []},
                        'progress.json': {'words': {}, 'cet': {'approved': ['proficient'], 'rejected': []}}}.items():
        (worker/name).write_text(json.dumps(value))
    (worker/'.gitignore').write_text('scripts/.cache-cet/\n')
    command('-C', worker, 'add', '.'); command('-C', worker, 'commit', '-m', 'fixture'); command('-C', worker, 'push', 'origin', 'main')
    command('clone', origin, phone)
    for key, value in [('user.name', 'Phone'), ('user.email', 'fixture@example.invalid')]: command('-C', phone, 'config', key, value)
    spec = importlib.util.spec_from_file_location('race', Path(__file__).with_name('add-cet-words.py'))
    race = importlib.util.module_from_spec(spec); spec.loader.exec_module(race)
    real_git, real_run = race.git, subprocess.run
    def checked_git(*args, repo=None):
        if args == ('remote', 'get-url', 'origin'): return 'git@github.com:DrivingGodJ/worddrill-data.git'
        return real_git(*args, repo=repo)
    incoming = {'words': {'phone': {'stage': 'recognize', 'lastSeen': 123}}, 'cet': {'approved': ['proficient'], 'rejected': []}}
    raced = []
    def run_with_phone_update(args, **kwargs):
        if args[:2] == ['git', '-C'] and Path(args[2]).resolve() == worker.resolve() and 'push' in args and not raced:
            raced.append(True)
            (phone/'progress.json').write_text(json.dumps(incoming))
            real_run(['git','-C',str(phone),'add','progress.json'],check=True,capture_output=True)
            real_run(['git','-C',str(phone),'commit','-m','phone progress'],check=True,capture_output=True)
            real_run(['git','-C',str(phone),'push','origin','main'],check=True,capture_output=True)
        return real_run(args, **kwargs)
    with patch.object(race, 'git', side_effect=checked_git), patch.object(subprocess, 'run', side_effect=run_with_phone_update), patch.object(
            race, 'build_scored_candidates', side_effect=AssertionError('approved fixture needs no source')):
        sys.argv = ['check', '--repo', str(worker)]
        race.main()
    assert raced and json.loads(command('--git-dir', origin, 'show', 'main:progress.json')) == incoming
    assert json.loads(command('--git-dir', origin, 'show', 'main:data/words.json'))['words'][0]['id'] == 'proficient'
    assert command('-C', worker, 'rev-list', '--count', 'origin/main..HEAD').strip() == '0'
print('Private data race check passed: phone progress survives concurrent automatic vocabulary push.')
