#!/usr/bin/env python3
"""Move chapter WAV files from the translator repo to a private Hugging Face dataset."""

from __future__ import annotations

import os
import re
import subprocess
import sys
import time
from pathlib import Path

from huggingface_hub import HfApi
from huggingface_hub.hf_api import RepoFile

CHAPTER_WAV_RE = re.compile(r"^chap_(\d+)\.wav$", re.IGNORECASE)
DEFAULT_DATASET_ID = "heinthantzin3424/novel-audio-test"
VERIFY_ATTEMPTS = 5
VERIFY_DELAY_SECONDS = 3


def require_env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise SystemExit(f"Missing required environment variable: {name}")
    return value


def parse_int_env(name: str, default: int | None = None) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        if default is None:
            raise SystemExit(f"Missing required environment variable: {name}")
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise SystemExit(f"{name} must be an integer, got {raw!r}") from exc


def run_git(translator_dir: Path, args: list[str], check: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        ["git", "-C", str(translator_dir), *args],
        check=False,
        text=True,
        capture_output=True,
    )
    if check and result.returncode != 0:
        stderr = (result.stderr or result.stdout or "").strip()
        raise SystemExit(f"git {' '.join(args)} failed: {stderr}")
    return result


def list_audio_wavs(translator_dir: Path, novel_slug: str) -> list[tuple[int, str]]:
    audio_prefix = f"output/audio/{novel_slug}"
    result = run_git(
        translator_dir,
        ["ls-tree", "-r", "--name-only", "HEAD", "--", audio_prefix],
    )
    found: list[tuple[int, str]] = []
    for line in result.stdout.splitlines():
        rel_path = line.strip().replace("\\", "/")
        if not rel_path:
            continue
        match = CHAPTER_WAV_RE.match(Path(rel_path).name)
        if not match:
            continue
        found.append((int(match.group(1)), rel_path))
    found.sort(key=lambda item: item[0])
    return found


def write_wav_from_git(translator_dir: Path, rel_path: str, local_path: Path) -> None:
    result = subprocess.run(
        ["git", "-C", str(translator_dir), "show", f"HEAD:{rel_path}"],
        check=False,
        capture_output=True,
    )
    if result.returncode != 0 or not result.stdout:
        stderr = (result.stderr or b"").decode("utf-8", errors="replace").strip()
        raise SystemExit(f"git show HEAD:{rel_path} failed: {stderr}")
    local_path.parent.mkdir(parents=True, exist_ok=True)
    local_path.write_bytes(result.stdout)


def materialize_wav(translator_dir: Path, rel_path: str) -> Path:
    local_path = translator_dir / rel_path
    if local_path.is_file() and local_path.stat().st_size > 0:
        return local_path

    # Cone-mode sparse clones skip nested WAV paths. `git checkout HEAD -- file`
    # then fails with "pathspec did not match", and `sparse-checkout add` rejects
    # file paths because cone mode only accepts directories.
    checkout = run_git(
        translator_dir,
        ["checkout", "--ignore-skip-worktree-bits", "HEAD", "--", rel_path],
        check=False,
    )
    if checkout.returncode != 0 or not local_path.is_file() or local_path.stat().st_size <= 0:
        write_wav_from_git(translator_dir, rel_path, local_path)

    if not local_path.is_file() or local_path.stat().st_size <= 0:
        raise SystemExit(f"Failed to materialize WAV file: {rel_path}")
    return local_path


def remote_file_size(api: HfApi, dataset_id: str, path_in_repo: str, token: str) -> int | None:
    infos = api.get_paths_info(
        dataset_id,
        [path_in_repo],
        repo_type="dataset",
        token=token,
    )
    for info in infos:
        if isinstance(info, RepoFile) and info.path == path_in_repo:
            return int(info.size)
    return None


def ensure_dataset(api: HfApi, dataset_id: str, token: str, novel_slug: str) -> None:
    api.create_repo(
        repo_id=dataset_id,
        repo_type="dataset",
        private=True,
        exist_ok=True,
        token=token,
    )
    readme_size = remote_file_size(api, dataset_id, "README.md", token)
    if readme_size is not None:
        return

    readme = (
        "---\n"
        "pretty_name: Novel Audio Test\n"
        "---\n\n"
        "# Novel chapter audio\n\n"
        "Private dataset of chapter WAV files moved from `novel-translator-by-htz`.\n\n"
        f"Current novel folder: `{novel_slug}/chap_XXXX.wav`.\n"
    )
    api.upload_file(
        path_or_fileobj=readme.encode("utf-8"),
        path_in_repo="README.md",
        repo_id=dataset_id,
        repo_type="dataset",
        token=token,
        commit_message="Add dataset README",
    )


def upload_wav(
    api: HfApi,
    dataset_id: str,
    token: str,
    local_path: Path,
    path_in_repo: str,
    chapter: int,
) -> None:
    local_size = local_path.stat().st_size
    existing_size = remote_file_size(api, dataset_id, path_in_repo, token)
    if existing_size == local_size:
        print(f"Skip upload chapter {chapter}: already on Hugging Face ({local_size} bytes)")
        return

    print(f"Uploading chapter {chapter}: {local_path.name} -> {path_in_repo} ({local_size} bytes)")
    api.upload_file(
        path_or_fileobj=str(local_path),
        path_in_repo=path_in_repo,
        repo_id=dataset_id,
        repo_type="dataset",
        token=token,
        commit_message=f"Upload {path_in_repo}",
    )


def verify_batch(
    api: HfApi,
    dataset_id: str,
    token: str,
    expected: list[tuple[str, int]],
) -> None:
    pending = list(expected)
    last_errors: list[str] = []
    for attempt in range(1, VERIFY_ATTEMPTS + 1):
        last_errors = []
        still_pending: list[tuple[str, int]] = []
        for path_in_repo, local_size in pending:
            remote_size = remote_file_size(api, dataset_id, path_in_repo, token)
            if remote_size != local_size:
                still_pending.append((path_in_repo, local_size))
                last_errors.append(
                    f"{path_in_repo}: local={local_size} remote={remote_size}"
                )
        if not still_pending:
            print(f"Verified {len(expected)} file(s) on Hugging Face")
            return
        pending = still_pending
        print(f"Verify attempt {attempt}/{VERIFY_ATTEMPTS} incomplete: {'; '.join(last_errors)}")
        time.sleep(VERIFY_DELAY_SECONDS)
    raise SystemExit("Hugging Face verification failed: " + "; ".join(last_errors))


def delete_and_push(
    translator_dir: Path,
    rel_paths: list[str],
    branch: str,
    start_chapter: int,
    end_chapter: int,
) -> None:
    # Materialized WAVs can still sit outside the cone sparse-checkout definition.
    run_git(translator_dir, ["rm", "--sparse", "-f", "--", *rel_paths])
    status = run_git(translator_dir, ["diff", "--cached", "--quiet"], check=False)
    if status.returncode == 0:
        print("No git changes after delete; skipping commit")
        return
    run_git(
        translator_dir,
        ["commit", "-m", f"Move audio chapters {start_chapter}-{end_chapter} to Hugging Face"],
    )
    run_git(translator_dir, ["push", "origin", branch])
    print(f"Deleted and pushed {len(rel_paths)} WAV file(s) from {branch}")


def main() -> int:
    hf_token = require_env("HF_TOKEN")
    novel_slug = require_env("NOVEL_SLUG")
    translator_branch = require_env("TRANSLATOR_BRANCH")
    dataset_id = os.getenv("HF_DATASET_ID", DEFAULT_DATASET_ID).strip() or DEFAULT_DATASET_ID
    translator_dir = Path(os.getenv("TRANSLATOR_DIR", "translator_repo")).resolve()
    start_chapter = parse_int_env("START_CHAPTER", 1)
    end_chapter = parse_int_env("END_CHAPTER", 1600)
    batch_size = parse_int_env("BATCH_SIZE", 10)

    if start_chapter > end_chapter:
        raise SystemExit("START_CHAPTER must be <= END_CHAPTER")
    if batch_size < 1:
        raise SystemExit("BATCH_SIZE must be >= 1")
    if not translator_dir.is_dir():
        raise SystemExit(f"Translator directory not found: {translator_dir}")

    wavs = [
        (chapter, rel_path)
        for chapter, rel_path in list_audio_wavs(translator_dir, novel_slug)
        if start_chapter <= chapter <= end_chapter
    ]
    if not wavs:
        raise SystemExit(
            f"No chap_*.wav files found for {novel_slug} in chapters {start_chapter}-{end_chapter}"
        )

    print(f"Dataset: {dataset_id}")
    print(f"Translator dir: {translator_dir}")
    print(f"Branch: {translator_branch}")
    print(f"Found {len(wavs)} WAV file(s) in chapters {start_chapter}-{end_chapter}")

    api = HfApi(token=hf_token)
    ensure_dataset(api, dataset_id, hf_token, novel_slug)

    for index in range(0, len(wavs), batch_size):
        batch = wavs[index : index + batch_size]
        batch_start = batch[0][0]
        batch_end = batch[-1][0]
        print(f"Processing batch chapters {batch_start}-{batch_end} ({len(batch)} file(s))")

        expected: list[tuple[str, int]] = []
        rel_paths: list[str] = []
        for chapter, rel_path in batch:
            local_path = materialize_wav(translator_dir, rel_path)
            path_in_repo = f"{novel_slug}/{Path(rel_path).name}"
            upload_wav(api, dataset_id, hf_token, local_path, path_in_repo, chapter)
            expected.append((path_in_repo, local_path.stat().st_size))
            rel_paths.append(rel_path)

        verify_batch(api, dataset_id, hf_token, expected)
        delete_and_push(translator_dir, rel_paths, translator_branch, batch_start, batch_end)

    print("Audio move complete")
    return 0


if __name__ == "__main__":
    sys.exit(main())
