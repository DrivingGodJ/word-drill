[简体中文](GUIDE.zh-CN.md) | **English**

# Usage, Configuration and Development

[Back to the project](../README.en.md)

## Quick start

Open the Wordbooks page to create or import a local wordbook or connect your own private GitHub repository. Add the site to your phone’s home screen for offline use. You can also open `index.html` directly. Full local PWA support requires localhost or HTTPS.

Under Agent prompts, select a title to preview its instructions or use the adjacent Copy button. Copying a prompt does not upload data.

- **Create a local wordbook** generates an importable JSON file for offline study.
- **Create a cloud wordbook** sets up a new or existing private repository for syncing words and progress.
- **Add words to a cloud wordbook** adds just the requested words to an existing private wordbook and preserves progress.
- **Submit a public wordlist** checks redistribution rights and removes private data. The agent must ask for confirmation before publishing the files and opening a pull request.

Set your daily new-word quota and retention target, then start a session. Recall the meaning before revealing choices; use `1`–`4` to answer and `Enter` to continue. Spelling hides the first-letter hint by default and requires correction after a mistake.

## Usage

**Learning rules:** FSRS-6 uses the bundled `ts-fsrs 5.4.2`. Target retention defaults to 90%, adjustable from 80–95%; it is a model target, not guaranteed accuracy. Promotion defaults to independent correct answers on 3 different days, plus stability of 7 days for recognition or 21 for spelling. These are this app's thresholds, not FSRS or Anki defaults.

**Daily new-word limits** are saved per deck. From the training page, select 调整新词量. Choose 0, 10, 20 or 40, or enter any whole number from 0 to 999 and select 应用. Zero means review only. The count resets at local midnight. Each word counts once on its first formal answer, even if incorrect or assisted. Leaving a round early counts only answered words. Lowering the limit preserves earlier work.

**Mixed practice** includes up to 40 questions per round. With enough of each kind, a round starts with a plan of 20 new words and 20 due reviews. Either kind can fill unused slots within the remaining daily allowance. When new words are available, the first appears within four questions. An incorrect or assisted answer may return once after three other questions. In a full round, a retry can defer a review near the end while keeping all planned new words. The summary counts actual new words, reviews and retries separately.

**Daily word preparation** runs on a separately configured server. Neither `meta.dailyWordTarget` nor the server’s supply target changes your daily new-word limit. The server cannot count unsynced offline practice. See the full reference for the older candidate mode and server configuration.

**Device synchronization** uses a private repository containing `data/words.json` and `progress.json`. On each device, open Wordbooks → Connect cloud repository. Enter `owner/repo` or the repository URL and a fine-grained token with Contents read/write access to that repository only. Test the connection, check the target and select Connect and sync. Enter the token directly in WordDrill and keep it out of agent chats.

Per-word state uses the latest practice time. Correct/wrong counts use the maximum rather than a sum; learning settings use the newer compatible version, while pronunciation remains device-specific. Concurrent writes reread and merge for up to 3 attempts. Fully offline devices cannot share a real-time daily quota.

**Progress protection:** storage remains `worddrill.v1`. The v6 migration preserves prior fields and FSRS state, backing up first to `worddrill.backup.before-v6`; older v5 backups remain. Corrupt or newer-version data is not blindly overwritten. Export before upgrading and refresh every device before syncing. Clearing site data removes progress and tokens; Clear Credentials removes only this device's sync configuration.

## Development and checks

Learning checks require **Node.js 20+**, with no dependency installation:

```bash
node scripts/check-learning.cjs
```

FlowUs synchronization and word import use Python 3. Preview before modifying files:

```bash
python3 scripts/sync-from-flowus.py --dry-run
python3 scripts/add-words.py --list words.txt --dry-run
python3 scripts/check-cet.py
```

Actual word-import runs may commit and push automatically. Use `--no-commit` for file-only changes and read the full reference first. Word IDs must remain stable; changing an ID creates a new word. Configure timers, private-progress reads and publication keys separately, and avoid running two word-preparation schedulers simultaneously.

## Documentation and support

- [Local Wordbook Authoring & Import Guide](LOCAL-WORDBOOK-GUIDE.en.md) (for standalone `worddrill-wordbook` `.json` files)
- [Public Wordlist Authoring & Contribution Guide (worddrill-wordlists)](https://github.com/DrivingGodJ/worddrill-wordlists/blob/main/docs/GUIDE.en.md)
- [Synchronization, migration, vocabulary, icons and scheduled preparation (Chinese)](../docs/readme-reference.zh-CN.md)
- [Learning research, exam requirements and evidence limits (Chinese)](../docs/learning-upgrade.md)
- [Report an issue](https://github.com/DrivingGodJ/word-drill/issues)

## License and credits

No standalone repository-wide license is declared. Bundled ts-fsrs in `vendor/` retains its MIT license. Dictionaries, frequencies and example sentences have separate sources; a dependency's license does not license the entire repository or all learning data.

## Private data repositories

The public app contains no vocabulary. Connect a private repository with `data/words.json` and `progress.json` on the Wordbooks page. Switch saved repositories independently; progress and offline caches are isolated. Add words with `python3 scripts/add-words.py --repo /path/to/data-repo --json-file batch.json --dry-run`. Data updates are read from the private GitHub API and do not deploy to Pages.
