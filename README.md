# action-bot-by-htz

GitHub Actions control repo that clones the private [novel-translator-by-htz](https://github.com/heinthantzin-6373/novel-translator-by-htz) repo, runs translation / TTS, then commits results back.

## Workflows

| Workflow | File | What it runs |
|---|---|---|
| Novel Translator | `.github/workflows/translate.yml` | `action/server_translater.py` |
| Novel Text-to-Speech | `.github/workflows/tts.yml` | `action/server_tts.py` |

Both are **manual** (`workflow_dispatch`).

## Secrets to set (repo → Settings → Secrets and variables → Actions)

### Required for both workflows

| Secret | Example / notes |
|---|---|
| `PAT_TOKEN` | GitHub PAT with `repo` access to clone + push `novel-translator-by-htz` |
| `NOVEL_SLUG` | e.g. `reverend-insanity` (output folder / file names) |
| `GEMINI_API_KEYS` | Comma-separated keys: `key1,key2,key3` |

### Required for Translate only

| Secret | Example / notes |
|---|---|
| `GEMINI_MODEL_NAME` | e.g. `models/gemini-3-flash-preview` |
| `BASE_URL_TEMPLATE` | e.g. `https://cdn.novelworlds.org/novels/{novel_slug}/pack_{pack_num}.zip` |

### TTS notes

TTS does **not** need extra secrets beyond `PAT_TOKEN`, `NOVEL_SLUG`, and `GEMINI_API_KEYS`.

Model / voice are **workflow inputs** (with defaults):

| Input | Default |
|---|---|
| `GEMINI_TTS_MODEL_NAME` | `gemini-2.5-flash-preview-tts` |
| `GEMINI_TTS_VOICE` | `Schedar` |
| `START_CHAPTER` / `END_CHAPTER` | `1` / `1` |
| `START_API_INDEX` | `0` |
| `TRANSLATOR_BRANCH` | `main` |

### TTS prerequisite

After checkout of `TRANSLATOR_BRANCH`, chapter XML must already exist:

`output/xml/${NOVEL_SLUG}/chap_XXXX.xml`

If that folder/files are missing, the workflow exits immediately.

TTS writes:

`output/audio/${NOVEL_SLUG}/chap_XXXX.wav`

WAVs are uploaded as Actions artifacts (14 days) and committed back to the translator branch.

## How to run

1. Open this repo on GitHub → **Actions**
2. Pick **Novel Translator** or **Novel Text-to-Speech**
3. **Run workflow** → set chapter range / branch → Run
