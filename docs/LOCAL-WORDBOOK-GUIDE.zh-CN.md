**简体中文** | [English](LOCAL-WORDBOOK-GUIDE.en.md)

# 本地词库构建与导入指南

[返回仓库首页](../README.md) · [使用与配置指南](GUIDE.zh-CN.md)

本指南面向想**离线制作一份 `.json` 词库并直接导入 WordDrill** 的用户（无论是网页版，还是 Windows / macOS / Android 客户端）。

> [!IMPORTANT]
> **先区分两种词表格式（最常见报错原因）**
> - **本地词库导入包（本指南说明的格式）**：顶层必须包含 `"format": "worddrill-wordbook"`、`version`、`book`、`vocabulary` 与 `progress`。用于「**词库 → 本地词库 → 导入词库**」以及桌面端/Android 本地离线目录。
> - **公开词表 / 云端仓库格式**（`{ "meta": {...}, "words": [...] }`）：用于公开词表仓库（需配合 `index.json` 在「**+ 新建词库 → 词表源仓库**」中拉取）或私有云端仓库的 `data/words.json`。**不能**直接在「导入词库」中选择。如果你要把词表提交到公开仓库或查看公开词表规范，请查阅：[worddrill-wordlists · 词表构建与提交指南](https://github.com/DrivingGodJ/worddrill-wordlists/blob/main/docs/GUIDE.zh-CN.md)。

---

## 1. 完整可导入示例（直接照抄可用）

将下面内容保存为 **UTF-8（无 BOM）** 的 `.json` 文件（例如 `my-wordbook.json`），即可直接在 WordDrill 的「**词库 → 本地词库 → 导入词库**」导入并开始背诵：

```json
{
  "format": "worddrill-wordbook",
  "version": 1,
  "book": {
    "name": "示例本地词库",
    "type": "local",
    "sources": ["自定义整理"]
  },
  "vocabulary": {
    "meta": {
      "name": "示例本地词库",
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

## 2. 顶层结构说明（对齐 `parseWordbookBundle`）

| 字段 | 级别 | 说明 |
| :--- | :--- | :--- |
| `format` | **必填** | 固定为 `"worddrill-wordbook"`。缺少或写成其他值会在导入时直接提示「词库文件格式不对」。 |
| `version` | **必填** | 固定为数字 `1`。 |
| `book` | 推荐 | 建议包含 `name`（导入后显示在词库卡片上的名称）、`"type": "local"` 与 `sources`（来源标签数组）。 |
| `vocabulary` | **必填** | 词库主体对象，至少包含非空数组 `words`，以及可选的 `meta`、`distractors`（词库外认词干扰项数组 `[{"w":"...","pos":"n.","meaning":"..."}]`）。 |
| `progress` | **必填** | 学习进度对象。全新自制词库固定填 `{"version": 6, "words": {}}`；从 WordDrill 导出的备份则会带上各词的 FSRS 记忆记录。 |

---

## 3. 词条字段规范（`vocabulary.words`）

| 字段 | 级别 | 类型 | 规范与注意事项 |
| :--- | :--- | :--- | :--- |
| `id` | **必填** | `string` | 唯一且稳定的标识符，**同一词库内严禁重复**。推荐由 `word` 转为小写连字符 slug（如 `"fossil-fuel"`），不要随意用 `u1-001` 流水号；修改已有词条 `id` 会丢掉该词历史进度。 |
| `word` | **必填** | `string` | 英文词头或短语，去除首尾空白，不夹杂音标或中文注释。 |
| `meaning` | **必填** | `string` | 清晰简洁的中文释义，多义项用全角分号 `；` 分隔。**不要重复写入词性前缀**（如已填 `"pos": "n."`，这里写 `"城市化"`，不要写 `"n. 城市化"`）。 |
| `tags` | **必填** | `string[]` | 训练模式标签，**只允许 `["拼写"]`（认词+拼写）或 `["只认"]`（只认不拼）**。切勿写成 `["认读"]` 等自造标签——客户端默认规则下，非 `"只认"` 的词条会按需要拼写处理。 |
| `pos` | **强烈推荐** | `string` | 规范词性，带句点，多词性用 `/` 拼接（如 `"n."`、`"v."`、`"adj."`、`"adv."`、`"n./v."`）。用于认词题筛选同词性干扰项。 |
| `example` | **强烈推荐** | `string` | 完整英文例句。符合下方语境填空条件时会自动解锁「语境填空」加练。 |
| `exampleZh` | **强烈推荐** | `string` | 与 `example` 一一对应的中文译文。 |
| `difficulty` | 推荐 | `1 \| 2 \| 3 \| 4 \| 5` | 难度分级（1 最基础，5 最难），供每日智能选词按「难易搭配 / 先易后难 / 难词优先」排序。 |
| `freq` | 推荐 | `integer` | 词频正整数排名（数值越小越常用），与 `difficulty` 共同计算综合难度分；缺失时客户端会按词长与义项自动估算。 |
| `phonetic` | 可选 | `string` | IPA 音标内容。**不要带外层 `/` 斜杠**（写 `"ˈbentʃmɑːk"`，不要写 `"/ˈbentʃmɑːk/"`，WordDrill 展示时会自动加 `/.../`）。 |
| `collocations` | 可选 | `string[]` | 1–3 条常见搭配，如 `["in jeopardy（处于危险中）"]`。 |

### 语境填空例句检查标准（对齐 `hasFillExample`）

当 `example` 满足以下条件时，该词会自动进入「语境填空」题池：
- 英文单词数不少于 `5` 词（建议 `5`–`35` 词且总长度 `≤ 240` 字符）；
- 以 `.`、`!` 或 `?`（可带闭合引号）结尾，推荐首字母大写；
- **不能**包含任何下划线 `_`、省略号 `...` / `…` 或 HTML 标签；
- 句子中以完整单词边界包含目标词 `word`（不区分大小写）；
- 配套准确的中文翻译 `exampleZh`。

---

## 4. 一键转换与本地校验（`scripts/check-local-wordbook.py`）

仓库内置了零依赖的 Python 3 校验与转换脚本：

```bash
# 1）直接校验自己编写的本地词库包
python3 scripts/check-local-wordbook.py /path/to/my-wordbook.json

# 2）如果你手里已有 { "meta": {...}, "words": [...] } 格式的词表文件，一键包装成可直接导入的本地词库
python3 scripts/check-local-wordbook.py --wrap /path/to/wordlist.json -o /path/to/my-wordbook.json --name "新视野 Unit 1"
```

校验脚本会检查 JSON 完整性（排查 AI 生成时半途截断）、`format` 标识、唯一 `id`、`tags` 合法值（拦下无效的 `["认读"]`）、音标双斜杠警告、释义词性重复警告，以及语境填空例句覆盖率。

---

## 5. 导入到 WordDrill 的方式

1. **所有端通用（推荐）**：打开 WordDrill →「**词库**」→「**本地词库**」卡片右上角点击「**导入词库**」，选择校验通过的 `.json` 文件即可完成导入并自动激活（含 `progress` 进度）。
2. **桌面端 / Android 客户端离线目录**：如果你使用本地客户端，也可以在「词库管理 → 打开词库位置」中查看或备份导入后的词库文件：
   - **Windows**：`文档\WordDrill\wordbooks`
   - **macOS**：`文稿/WordDrill/wordbooks`
   - **Android**：`Android/data/com.drivinggodj.worddrill/files/wordbooks`

---

## 6. 常见失败原因排查清单

| 报错或异常现象 | 常见原因 | 解决方法 |
| :--- | :--- | :--- |
| 导入提示 JSON 解析失败 / 突然截断 | 让 AI 一次性输出几十上百个词时响应被长度上限截断，文件末尾缺少 `]}` | 缩小单批词数（例如每次 20–30 词）或用脚本拼接后再跑一次 `python3 scripts/check-local-wordbook.py` 验证完整闭合。 |
| 提示「词库文件格式不对，需同时包含单词表与学习进度」 | 误用了公开词表格式 `{ "meta": ..., "words": [...] }` | 用上文 `--wrap` 命令包装成 `format: "worddrill-wordbook"` 格式，或改由公开/私有仓库加载。 |
| 标了「只认」还是让练拼写 | `tags` 写成了 `["认读"]` 等非约定值 | 批量替换为严格的 `["只认"]`。 |
| 界面里音标显示 `//...//` | `phonetic` 自己多写了外层 `/` | 去掉首尾斜杠（例如 `"/dred/"` → `"dred"`）。 |
| 词卡上显示 `n. n. 城市化` | `pos` 与 `meaning` 里都写了词性 | 保留 `pos`，从 `meaning` 开头去掉词性前缀。 |
