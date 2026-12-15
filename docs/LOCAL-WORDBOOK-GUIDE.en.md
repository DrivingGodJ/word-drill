[简体中文](LOCAL-WORDBOOK-GUIDE.zh-CN.md) | **English**

# Authoring & Importing Local Wordbooks

[Back to README](../README.en.md) · [User Guide](GUIDE.en.md)

This guide explains how to build a standalone `.json` wordbook file that can be imported directly into WordDrill across Web, Windows, macOS, and Android.

> [!IMPORTANT]
> **Understand the two different WordDrill JSON formats first**
> - **Local wordbook bundle (this guide)**: requires `"format": "worddrill-wordbook"`, `version: 1`, `book`, `vocabulary`, and `progress`. Used by **Wordbooks → Local Wordbooks → 导入词库 (Import Wordbook)** and native desktop/Android offline storage folders.
> - **Public wordlist / cloud repo deck (`{ "meta": {...}, "words": [...] }`)**: used in public wordlist repositories (registered in `index.json` and fetched via **+ Create Wordbook → Source Repository**) or private cloud repos (`data/words.json`). It **cannot** be imported directly via **Import Wordbook** unless wrapped. For contributing to public wordlist repos, see [worddrill-wordlists · Authoring & Contribution Guide](https://github.com/DrivingGodJ/worddrill-wordlists/blob/main/docs/GUIDE.en.md).

---

## 1. Complete Ready-to-Import Example

Save the following as a UTF-8 (no BOM) `.json` file (e.g., `my-wordbook.json`) and import it via **Wordbooks → 导入词库**:

```json
{
  "format": "worddrill-wordbook",
  "version": 1,
  "book": {
    "name": "Sample Local Wordbook",
    "type": "local",
    "sources": ["Custom"]
  },
  "vocabulary": {
    "meta": {
      "name": "Sample Local Wordbook",
      "updated": "2026-12-15",
      "count": 2
    },
    "words": [
      {
        "id": "urbanization",
        "word": "urbanization",
        "pos": "n.",
        "meaning": "城市化",
        "phonetic": "ˌɜːbənaɪˈzeɪʃən",
        "example": "Rapid urbanization has transformed small towns into busy cities.",
        "exampleZh": "快速的城市化把小城镇变成了繁忙的城市。",
        "tags": ["拼写"],
        "difficulty": 2,
        "freq": 4200,
        "collocations": ["rapid urbanization（快速城市化）"]
      },
      {
        "id": "predominantly",
        "word": "predominantly",
        "pos": "adv.",
        "meaning": "绝大多数地；主要地",
        "phonetic": "prɪˈdɒmɪnəntli",
        "example": "The local economy is predominantly based on tourism and farming.",
        "exampleZh": "当地经济主要以旅游业和农业为主。",
        "tags": ["只认"],
        "difficulty": 3,
        "freq": 7500
      }
    ],
    "distractors": []
  },
  "progress": {
    "version": 6,
    "words": {}
  }
}
```

---

## 2. Top-Level Bundle Structure (`parseWordbookBundle`)

| Field | Level | Description |
| :--- | :--- | :--- |
| `format` | **Required** | Must equal `"worddrill-wordbook"`. Any other value or omitted field is rejected on import. |
| `version` | **Required** | Set to `1`. |
| `book` | Recommended | Should contain `name` (display title on the wordbook card), `"type": "local"`, and `sources` (string array). |
| `vocabulary` | **Required** | Contains non-empty `words` array, plus optional `meta` and `distractors` (`[{"w":"...","pos":"n.","meaning":"..."}]`). |
| `progress` | **Required** | Learning state store. Use `{"version": 6, "words": {}}` for a fresh deck; exported backups preserve full FSRS records. |

---

## 3. Word Entry Schema (`vocabulary.words`)

| Field | Level | Type | Rules & Notes |
| :--- | :--- | :--- | :--- |
| `id` | **Required** | `string` | Unique stable string ID, **never duplicated within the same deck**. Lowercase hyphenated word slugs (e.g. `"fossil-fuel"`) are recommended over unit numbers so cross-deck deduplication works cleanly and progress never resets. |
| `word` | **Required** | `string` | Trimmed English headword or phrase without phonetics or notes. |
| `meaning` | **Required** | `string` | Concise Chinese meaning; separate multiple senses with `；`. **Do not repeat POS prefixes** like `n.` or `v.` when `pos` is supplied. |
| `tags` | **Required** | `string[]` | **Strictly `["拼写"]`** (recognition + spelling) or **`["只认"]`** (recognition only). Never invent labels like `["认读"]` — WordDrill treats anything other than `"只认"` as requiring spelling under default settings. |
| `pos` | **Strongly recommended** | `string` | Part of speech with trailing dot, joined by `/` (e.g. `"n."`, `"v."`, `"adj."`, `"adv."`, `"n./v."`). Used to pick same-POS distractors. |
| `example` | **Strongly recommended** | `string` | Complete English sentence; unlocks **Context Fill** when quality rules pass. |
| `exampleZh` | **Strongly recommended** | `string` | Accurate Chinese translation for `example`. |
| `difficulty` | Recommended | `1 \| 2 \| 3 \| 4 \| 5` | Difficulty tier (`1` easiest → `5` hardest) used by daily new-word scheduling. |
| `freq` | Recommended | `integer` | Positive frequency rank (lower = more common). If omitted, WordDrill estimates difficulty from length and sense count. |
| `phonetic` | Optional | `string` | IPA transcription **without outer `/` slashes** (use `"ˈbentʃmɑːk"`, not `"/ˈbentʃmɑːk/"`, as WordDrill wraps it in `/.../`). |
| `collocations` | Optional | `string[]` | 1–3 common phrases, e.g. `["in jeopardy（处于危险中）"]`. |

### Context-Fill Example Rules (`hasFillExample`)

An entry enters **Context Fill** practice when `example`:
- Has at least `5` words (recommended `5`–`35` words, `≤ 240` chars);
- Ends with `.`, `!`, or `?` (optionally followed by a closing quote);
- Contains **no** underscores (`_`), ellipses (`...` / `…`), or HTML tags;
- Matches `word` on whole-word boundaries (case-insensitive);
- Has a matching Chinese translation in `exampleZh`.

---

## 4. One-Command Validation & Conversion (`scripts/check-local-wordbook.py`)

Run the zero-dependency Python 3 helper before importing:

```bash
# Validate a local wordbook bundle
python3 scripts/check-local-wordbook.py /path/to/my-wordbook.json

# Wrap a { "meta": ..., "words": [...] } wordlist JSON into an importable local wordbook bundle
python3 scripts/check-local-wordbook.py --wrap /path/to/wordlist.json -o /path/to/my-wordbook.json --name "My Custom Deck"
```

---

## 5. Importing into WordDrill

1. **Web / Desktop / Android**: Go to **Wordbooks → Local Wordbooks → 导入词库** and select your validated `.json` file.
2. **Native Offline Wordbooks Directories** (synced automatically once imported in Desktop/Android):
   - **Windows**: `Documents\WordDrill\wordbooks`
   - **macOS**: `Documents/WordDrill/wordbooks`
   - **Android**: `Android/data/com.drivinggodj.worddrill/files/wordbooks`

---

## 6. Troubleshooting Common Errors

| Symptom / Error | Root Cause | Fix |
| :--- | :--- | :--- |
| JSON parse error / mid-word cut-off | LLM output hit token limit and truncated the JSON before closing `]}` | Generate smaller batches or use scripts, then validate with `python3 scripts/check-local-wordbook.py`. |
| 「词库文件格式不对，需同时包含单词表与学习进度」 | Passing a bare `{ "meta": ..., "words": [...] }` wordlist JSON directly | Convert with `--wrap`, or load it through a public/private wordlist repo. |
| `"只认"` intent still prompts spelling | Used `["认读"]` instead of `["只认"]` | Change `"认读"` to `"只认"`. |
| UI displays `//...//` around phonetics | `phonetic` included outer slashes `/` | Strip leading and trailing `/` from `phonetic`. |
| Card shows duplicated POS (`n. n. 城市化`) | `meaning` repeated the `pos` prefix | Remove the leading POS abbreviation from `meaning`. |
