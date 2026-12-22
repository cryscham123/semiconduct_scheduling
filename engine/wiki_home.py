"""Publish linked GitHub Wiki documents from the validated default project."""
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
        raise ValueError("Wiki 자동 영역의 시작·끝 표시를 확인하세요")
    return before + block + tail.partition(END)[2]


TEMPLATES = ("Overview", "Requirements", "Domain", "Design", "Research", "Guide")
TEMPLATE_DIR = Path(__file__).resolve().parents[1] / ".agents/skills/team-knowledge/templates"
SLUG = r"(?:" + "|".join(TEMPLATES) + r")(?:-[a-z0-9]+)*"
OWNED = "<!-- team-wiki:document -->"


def articles(root, base, code, docs, nodes, flags, changed=()):
    directory = root / "wiki-pages"
    if directory.is_symlink() or (directory.exists() and not directory.is_dir()):
        raise ValueError("wiki-pages 경로 확인")
    if not directory.exists():
        return {}
    check = wiki.model.require
    files = list(directory.glob("*.md"))
    for path in files:
        if path.is_symlink() or not path.is_file() or not re.fullmatch(SLUG, path.stem):
            raise ValueError(f"Wiki 문서 이름 확인 {path.name}")
    result = {}
    for path in sorted(files, key=lambda p: (TEMPLATES.index(p.stem.split("-")[0]), p.stem)):
        kind = path.stem.split("-")[0]
        template = TEMPLATE_DIR / f"{kind}.md"
        if template.is_symlink() or not template.is_file():
            raise ValueError(f"Wiki 양식 경로 확인 {template.name}")
        label = template.read_text(encoding="utf-8").splitlines()[0][2:]
        text = path.read_text(encoding="utf-8").strip()
        check("<!--" not in text and not re.search(r"^# ", text[1:], re.M), f"{path.name} 초안 표시 확인")
        lead, *sections = re.split(r"^## ", text, flags=re.M)
        title, _, summary = lead.partition("\n")
        summary = summary.strip()
        check(title.startswith("# ") and title[2:].strip() and summary and "\n" not in summary
              and sections, f"{path.name} 제목과 소개, 본문 확인")
        body = [OWNED, f"[문서 목록]({base}/wiki) · {plain(label)}", "",
                f"# {plain(title[2:])}", "", plain(summary), ""]
        sources = set()
        keys: set[str] = set()
        for section in sections:
            header, _, prose = section.partition("\n")
            heading, _, refs = header.partition(" | ")
            ids = refs.split()
            check(heading.strip() and ids and len(set(ids)) == len(ids)
                  and all(k.startswith("K-") and k in docs for k in ids),
                  f"{path.name} 근거 확인 {header}")
            keys.update(ids)
            links = []
            warnings: list[str] = []
            body += ["## " + plain(heading), ""]
            for key in ids:
                doc = docs[key]
                sources.update(doc["evidence"])
                status = doc["properties"].get("status")
                link = f"[{key}]({code}knowledge/{key}.json)"
                links.append(link + (f" {plain(status)}" if status else ""))
                for ref in [key, *doc["evidence"]]:
                    warnings.extend(f"{ref} · {note}" for note in flags.get(ref, []))
                prose = prose.replace("{{" + key + "}}", plain(doc["scope"]))
            check(prose.strip() and "{{" not in prose and "}}" not in prose,
                  f"{path.name} 빈 절 또는 본문 참조 확인 {header}")
            if warnings:
                body += ["> **근거 확인 필요** " + " / ".join(dict.fromkeys(warnings)), ""]
            body += [prose.strip(), "", " · ".join(links), ""]
        body += ["## 근거 자료", ""]
        for source in sorted(sources):
            body.append(f"- [{source} · {plain(nodes[source]['title'])}]({code}sources/{source}.md)")
        touched = (keys | sources).intersection(changed)
        if touched:
            source = path.relative_to(wiki.ENGINE.parent) if path.is_relative_to(wiki.ENGINE.parent) else path.relative_to(root)
            print(f"::warning file={source}::설명 재검토 · {', '.join(sorted(touched))}")
        result["Team-" + path.stem] = (label, title[2:], summary, keys, body)
    for slug, (_, _, _, _, body) in result.items():
        for link in re.findall(r"\]\((Team-[^)]*)\)", "\n".join(body)):
            check(link in result, f"{slug} 문서 링크 확인 {link}")
    return result


def publish(directory, content):
    """Validate all writes first. Never remove a page or stage unrelated Wiki files."""
    targets = dict(content)
    for path in directory.glob("Team-*.md"):
        if path.stem in targets or not re.fullmatch("Team-" + SLUG, path.stem):
            continue
        if path.is_file() and not path.is_symlink():
            current = path.read_bytes().decode()
            if BEGIN + "\n" + OWNED in current:
                targets[path.stem] = OWNED + "\n이 문서는 보관되었습니다. [현재 문서 목록](Home)"
    writes = {}
    for slug, body in targets.items():
        if slug != "Home" and not re.fullmatch("Team-" + SLUG, slug):
            raise ValueError(f"Wiki 경로 확인 {slug}")
        path = directory / (slug + ".md")
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise ValueError(f"Wiki 문서 경로 확인 {slug}")
        current = path.read_bytes().decode() if path.exists() else ""
        updated = managed(current, body)
        if current != updated:
            writes[path] = updated.encode()
    for path, data in writes.items():
        path.write_bytes(data)
    return list(writes)


def pages(root, repo, pulls, site="", changed=()):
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
    flags: dict[str, list[str]] = {}
    notes = {"supersedes": "대체됨", "invalidates": "무효화", "contradicts": "반례"}
    for other, rel, to in sorted(edges):
        if rel in notes:
            flags.setdefault(to, []).append(f"{notes[rel]} · {other}")
    articles_by_slug = articles(root, base, code + prefix, docs, nodes, flags, changed)
    result = {}
    if articles_by_slug:
        out += ["### 어디부터 읽을까?", "", "| 문서 | 읽고 나면 알 수 있는 것 |", "| --- | --- |"]
        covered = set()
        for slug, (_, heading, intro, keys, body) in articles_by_slug.items():
            url = f"{base}/wiki/{slug}"
            out.append(f"| [{plain(heading)}]({url}) | {plain(intro)} |")
            covered.update(keys)
            result[slug] = "\n".join(body)
        entities = [n for n in entities if n["id"] not in covered]
        out.append("")
    if entities:
        out += ["### 추가 지식" if articles_by_slug else "### 프로젝트 지식", ""]
    elif not articles_by_slug:
        out += ["아직 등록된 지식이 없습니다. 첫 자료의 출처와 확인한 사실을 제안하면 병합 후 이곳에 표시됩니다.", ""]
    for n in entities:
        key = n["id"]
        entry = f"{code}{prefix}knowledge/{key}.json"
        sources = [f"[{plain(nodes[s]['title'])}]({code}{prefix}sources/{s}.md)"
                   for s in docs[key]["evidence"]]
        if flags.get(key):
            out += ["> **" + " / ".join(flags[key]) + "**", ""]
        out += [f"#### {plain(n['title'])}", "", plain(n["text"]), "",
                f"[{key}]({entry}) · {n['date']} · " + " · ".join(sources), ""]
    if decisions:
        out += ["<details>", "<summary>결정 이력과 근거 PR</summary>", ""]
        for item in sorted(decisions, key=lambda n: int(n["id"].split("/")[0][3:]), reverse=True):
            key = item["id"]
            number = key.split("/")[0][3:]
            out.append(f"- [{key}]({base}/pull/{number}) — {plain(item['title'])}")
        out.extend(["", "</details>", ""])
    out.append(f"_기본 브랜치의 [지식 원본]({base}/tree/{gh.DEFAULT_BRANCH}/{prefix}knowledge)과 병합된 결정에서 갱신합니다. 직접 작성하는 내용은 자동 영역 밖에 남겨 주세요._")
    return {"Home": "\n".join(out), **result}


def render(root, repo, pulls, site=""):
    return pages(root, repo, pulls, site)["Home"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--home", type=Path)
    parser.add_argument("--check", action="store_true", help="Check documents offline")
    parser.add_argument("--base", help="Compare cited records with a Git commit")
    parser.add_argument("--stage", action="store_true", help="Stage only changed Wiki files")
    parser.add_argument("--site", default="")
    parser.add_argument("--pulls", type=Path, help="JSON array of PR metadata")
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9_-]+/[A-Za-z0-9_.-]+", args.repo):
        parser.error("OWNER/REPO 확인")
    root = wiki.project_root()
    if args.check:
        changed = set()
        if args.base:
            docs, edges = wiki.model.records(root)
            changed = wiki.changes(root, args.base, docs, wiki.model.dependencies(docs, edges))
        print("Wiki 문서 검증", *pages(root, args.repo, [], changed=changed))
        return
    if not args.home or args.home.is_symlink() or args.home.name != "Home.md":
        parser.error("일반 Home.md 경로를 지정하세요")
    if args.pulls:
        pulls = json.loads(args.pulls.read_text(encoding="utf-8"))
    else:
        raw = subprocess.check_output(["gh", "api", "--paginate",
            f"repos/{args.repo}/pulls?state=closed&per_page=100",
            "--jq", ".[] | select(.merged_at != null) | {number,merged_at,base:{ref:.base.ref},body} | @json"], text=True)
        pulls = [json.loads(row) for row in raw.splitlines() if row.strip()]
    content = pages(root, args.repo, pulls, args.site)
    directory = args.home.parent
    paths = publish(directory, content)
    if paths and args.stage:
        subprocess.run(["git", "add", "--", *(p.name for p in paths)], cwd=directory, check=True)


if __name__ == "__main__":
    main()
