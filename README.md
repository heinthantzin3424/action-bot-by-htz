# action-bot-by-htz

GitHub Actions control repo that clones the private [novel-translator-by-htz](https://github.com/heinthantzin3424/novel-translator-by-htz) repo, runs translation / TTS, then commits results back. A separate workflow moves generated chapter audio to Hugging Face.

## Workflows

| Workflow | File | What it runs |
|---|---|---|
| Novel Translator | `.github/workflows/translate.yml` | `action/server_translater.py` |
| Novel Text-to-Speech | `.github/workflows/tts.yml` | `action/server_tts.py` |
| Move Novel Audio to Hugging Face | `.github/workflows/upload-audio.yml` | `action/upload_audio_to_hf.py` |
| Restore Hugging Face Audio | `.github/workflows/restore-hf-audio.yml` | Git restore on the Hugging Face dataset |

All workflows are **manual** (`workflow_dispatch`).

## Secrets to set (repo → Settings → Secrets and variables → Actions)

### Required for Translate and TTS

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

### Optional

| Secret | Example / notes |
|---|---|
| `TRANSLATOR_REPO` | `owner/name` of the translator repo. Default: `heinthantzin3424/novel-translator-by-htz` |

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

### Hugging Face audio move

This workflow **moves** existing translator WAV files to the private dataset:

https://huggingface.co/datasets/heinthantzin3424/novel-audio-test

Required secrets:

| Secret | Example / notes |
|---|---|
| `PAT_TOKEN` | GitHub PAT with `repo` access to clone + push `novel-translator-by-htz` |
| `NOVEL_SLUG` | e.g. `reverend-insanity` |
| `HF_TOKEN` | Hugging Face write token for `heinthantzin3424` |

Workflow inputs:

| Input | Default |
|---|---|
| `START_CHAPTER` / `END_CHAPTER` | `1` / `1600` |
| `BATCH_SIZE` | `10` |
| `TRANSLATOR_BRANCH` | `feature/reverend-insanity` |

The job sparse-clones the translator branch, uploads `output/audio/${NOVEL_SLUG}/chap_XXXX.wav` to `${NOVEL_SLUG}/chap_XXXX.wav` on the dataset, verifies each batch, then deletes those WAV files from the translator branch and pushes.

If the dataset does not exist yet, the workflow creates it as a **private** dataset.

Deleting files from the branch tip does not rewrite git history. Old WAV blobs remain in earlier commits until a separate history rewrite.

### Hugging Face audio restore

This workflow restores deleted files on the same private dataset:

https://huggingface.co/datasets/heinthantzin3424/novel-audio-test

It clones the dataset with Git, checks out the selected paths from `RESTORE_COMMIT`, then creates a new commit and pushes. History stays intact.

Required secret:

| Secret | Example / notes |
|---|---|
| `HF_TOKEN` | Hugging Face write token for `heinthantzin3424` |

Workflow inputs:

| Input | Default |
|---|---|
| `RESTORE_COMMIT` | `9d28b3b` |
| `RESTORE_PATH` | empty (restore every file deleted after that commit) |

`RESTORE_COMMIT` must be a commit that still contains the files. If that hash is the deletion commit, use the previous commit instead.

## How to run

1. Open this repo on GitHub → **Actions**
2. Pick **Novel Translator**, **Novel Text-to-Speech**, **Move Novel Audio to Hugging Face**, or **Restore Hugging Face Audio**
3. **Run workflow** → set the inputs → Run
