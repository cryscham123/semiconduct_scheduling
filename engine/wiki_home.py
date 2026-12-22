"""Render the managed part of GitHub Wiki Home from the validated default project."""
import argparse
import html
import json
import re
import subprocess
from pathlib import Path
from urllib.parse import quote

from engine import github_links as gh, wiki
from viewer.build import snapshot

BEGIN = "<!-- team-wiki:start -->"
END = "<!-- team-wiki:end -->"


def plain(value):
    text = html.escape(" ".join(str(value).split()), quote=False)
    return re.sub(r"([\\`*_{}\[\]|~])", r"\\\1", text)


def managed(current, content):
    """Preserve user text verbatim and fail closed if delimiters were edited."""
    block = BEGIN + "\n" + content.strip() + "\n" + END
    if BEGIN not in current and END not in current:
        return current + ("\n\n" if current else "") + block + "\n"
    before, _, tail = current.partition(BEGIN)
    if current.count(BEGIN) != 1 or current.count(END) != 1 or END not in tail:
        raise ValueError("Wiki Home 자동 영역의 시작·끝 표시를 확인하세요")
    return before + block + tail.partition(END)[2]


def render(root, repo, pulls, site=""):
    if not re.fullmatch(r"[A-Za-z0-9_-]+/[A-Za-z0-9_.-]+", repo):
        raise ValueError("OWNER/REPO 확인")
    base = "https://github.com/" + repo
    prefix = "projects/team-wiki/" if root.resolve() == wiki.SYSTEM else ""
    code = f"{base}/blob/{quote(gh.DEFAULT_BRANCH, safe='/')}/"
    title = "공유 지식 시스템" if prefix else repo.split("/")[1]
    name = root / "team-wiki-name.txt"
    if name.is_file() and not name.is_symlink():
        title = name.read_text(encoding="utf-8").strip() or title
    data = snapshot(root, title, pulls=pulls)
    docs, edges = wiki.model.records(root)
    nodes = {n["id"]: n for n in data["nodes"]}
    entities = [n for n in nodes.values() if n["kind"] == "entity"]
    decisions = [n for n in nodes.values() if n["kind"] == "decision"]
    nav = [f"[저장소]({base})", f"[목표]({base}/milestones)", f"[업무]({base}/issues)", f"[변경 제안]({base}/pulls)"]
    if site:
        if not re.fullmatch(r"https?://[^\s<>()]+", site):
            raise ValueError("Pages URL 확인")
        nav.insert(0, f"[3D 지식 그래프]({site})")
    out = [f"## {plain(title)}", "", " · ".join(nav), ""]
    if not entities:
        out += ["아직 등록된 지식이 없습니다. 첫 자료의 출처와 확인한 사실을 제안하면 병합 후 이곳에 표시됩니다.", ""]
    else:
        out += ["### 프로젝트 지식", ""]
    for n in entities:
        key = n["id"]
        entry = f"{code}{prefix}knowledge/{key}.json"
        sources = [f"[{plain(nodes[s]['title'])}]({code}{prefix}sources/{s}.md)"
                   for s in docs[key]["evidence"]]
        notes = {"supersedes": "대체됨", "invalidates": "무효화", "contradicts": "반례"}
        flags = [f"{notes[rel]} · {other}" for other, rel, to in sorted(edges)
                 if to == key and rel in notes]
        if flags:
            out += ["> **" + " / ".join(flags) + "**", ""]
        out += [f"#### {plain(n['title'])}", "", plain(n["text"]), "",
                f"[{key}]({entry}) · {n['date']} · " + " · ".join(sources), ""]
    if decisions:
        out += ["### 채택한 결정", ""]
        for item in decisions:
            key = item["id"]
            number = key.split("/")[0][3:]
            out.append(f"- [{key}]({base}/pull/{number}) — {plain(item['title'])}")
        out.append("")
    out.append(f"_기본 브랜치의 [지식 원본]({base}/tree/{gh.DEFAULT_BRANCH}/{prefix}knowledge)과 병합된 결정에서 갱신합니다. 직접 작성하는 내용은 자동 영역 밖에 남겨 주세요._")
    return "\n".join(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--home", type=Path, required=True)
    parser.add_argument("--site", default="")
    parser.add_argument("--pulls", type=Path, help="JSON array of PR metadata")
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9_-]+/[A-Za-z0-9_.-]+", args.repo):
        parser.error("OWNER/REPO 확인")
    if args.home.is_symlink() or args.home.name != "Home.md":
        parser.error("일반 Home.md 경로를 지정하세요")
    if args.pulls:
        pulls = json.loads(args.pulls.read_text(encoding="utf-8"))
    else:
        raw = subprocess.check_output(["gh", "api", "--paginate",
            f"repos/{args.repo}/pulls?state=closed&per_page=100",
            "--jq", ".[] | select(.merged_at != null) | {number,merged_at,base:{ref:.base.ref},body} | @json"], text=True)
        pulls = [json.loads(row) for row in raw.splitlines() if row.strip()]
    content = render(wiki.project_root(), args.repo, pulls, args.site)
    current = args.home.read_bytes().decode() if args.home.exists() else ""
    updated = managed(current, content)
    if current != updated:
        args.home.write_bytes(updated.encode())


if __name__ == "__main__":
    main()
