"""Keep project notes outside Git. Export only a separately reviewed draft."""
import argparse
import hashlib
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING or __package__:
    from . import wiki
else:
    import wiki


def git(*args):
    return subprocess.check_output(["git", *args], cwd=wiki.ROOT, text=True).strip()


def space():
    if Path(git("rev-parse", "--show-toplevel")).resolve() != wiki.ROOT:
        raise ValueError("프로젝트 루트에서 실행하세요")
    origin = git("remote", "get-url", "origin")
    match = re.fullmatch(r"(?:git@github\.com:|https://github\.com/)"
                         r"([\w-]+)/([\w.-]+?)(?:\.git)?/?", origin)
    if not match or match[2] in (".", ".."):
        raise ValueError("GitHub origin 확인 필요")
    base = Path(os.getenv("XDG_DATA_HOME") or Path.home() / ".local/share").resolve()
    folder = base / "my_llm_wiki" / match[1].lower() / match[2].lower()
    if folder.resolve() != folder or folder.is_relative_to(wiki.ROOT):
        raise ValueError("개인 경로는 저장소 밖의 일반 디렉터리여야 합니다")
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if folder.stat().st_mode & 0o077:
        raise ValueError("개인 디렉터리 권한 확인 필요 (700)")
    return folder


def save(path, body):
    if not body.strip():
        raise ValueError("빈 기록")
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600),
                   "w", encoding="utf-8") as stream:
        stream.write(body)


def read(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError("일반 파일 확인 필요")
    return path.read_text(encoding="utf-8")


def review_id(path, body):
    return hashlib.sha256(f"{path}\0{body}".encode()).hexdigest()[:16]


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cmds = cli.add_subparsers(dest="action", required=True)
    cmds.add_parser("list")
    for name in ("save", "show", "prepare", "preview", "export"):
        cmd = cmds.add_parser(name)
        cmd.add_argument("note")
        if name in ("prepare", "preview", "export"):
            cmd.add_argument("target")
        if name == "export":
            cmd.add_argument("--reviewed", required=True)
    args = cli.parse_args()
    folder = space()
    if args.action == "list":
        for file in sorted(folder.glob("P-*.md")):
            if re.fullmatch(r"P-[0-9]{3,}", file.stem):
                print(file.stem)
        return
    if not re.fullmatch(r"P-[0-9]{3,}", args.note):
        raise ValueError("개인 ID 예시 P-001")
    note = folder / f"{args.note}.md"
    if args.action == "save":
        save(note, sys.stdin.read())
        print(note)
        return
    if args.action == "show":
        print(read(note))
        return
    if note.is_symlink() or not note.is_file() or not re.fullmatch(wiki.ID, args.target):
        raise ValueError("개인 기록 또는 대상 ID 확인 필요")
    draft = folder / f"{args.note}_{args.target}.md"
    if args.action == "prepare":
        # Never read the private note while building a proposal.
        save(draft, sys.stdin.read())
        print(draft)
        return
    body = read(draft)
    stamp = review_id(draft, body)
    if args.action == "preview":
        print(body)
        print("검토 코드", stamp)
        return
    if args.reviewed != stamp:
        raise ValueError("공유 문안 재확인 필요")
    if git("branch", "--show-current") in ("", "main", "master", wiki.gh.DEFAULT_BRANCH):
        raise ValueError("제안 브랜치에서 실행하세요")
    root = wiki.project_root()
    parent = root / wiki.FOLDERS[args.target[0]]
    if parent.resolve() != parent:
        raise ValueError("공유 경로 확인 필요")
    ext = ".json" if args.target.startswith("K-") else ".md"
    target = parent / (args.target + ext)
    wiki.load(root, candidate=(target, body))
    save(target, body)
    print("새 문서 작성 완료", target.relative_to(wiki.ROOT))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
