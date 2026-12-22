"""Validate domain records and derive task impact without writing GitHub state."""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING or __package__:
    from . import github_links as gh, relations as model
else:
    import github_links as gh
    import relations as model

FOLDERS, ID = model.FOLDERS, model.ID
ENGINE = Path(__file__).resolve().parent
ROOT = Path.cwd()
SYSTEM = ENGINE.parent / "projects/team-wiki"
DEMO = ENGINE.parent / "tests/fixtures/booking"
FACTORY = ENGINE.parent / "tests/fixtures/smart-factory"


def project_root():
    if ROOT == ENGINE.parent and not (ROOT / "ontology.json").exists():
        return SYSTEM
    return ROOT


def project_pull(root, pr, graph):
    """Validate former pilot decisions against their own model, never the product's."""
    if root.resolve() != SYSTEM or not pr.get("body"):
        return True
    section = model.section(pr["body"], "결정 근거")
    if not section:
        return True
    try:
        gh.decision_refs(pr, graph)
    except ValueError:
        # Migrated references must all resolve in one project. Unknown IDs still fail.
        gh.decision_refs(pr, load(FACTORY))
        return False
    return True


def load(root, candidate=None):
    return model.dependencies(*model.records(root, candidate))


def impact(graph, changed):
    affected = set(changed)
    unknown = affected.difference(graph)
    if unknown:
        raise ValueError("알 수 없는 ID: " + ", ".join(sorted(unknown)))
    while True:
        more = {key for key, refs in graph.items() if refs & affected} - affected
        if not more:
            return affected
        affected.update(more)


def scope(graph, ids):
    # Selecting an entire object includes its fields, never the reverse.
    return set(ids) | {ref for ref in graph if ref.partition(".")[0] in ids}


def report(graph, changed, issues):
    affected = impact(graph, scope(graph, changed))
    print("변경 대상:", ", ".join(sorted(changed)) or "없음")
    print("영향받는 기록:", ", ".join(sorted(affected - set(changed))) or "없음")
    if issues is None:
        print("업무 미조회")
        return
    deps, candidates = {}, set()
    for item in issues:
        if item.get("state") != "open" or "pull_request" in item:
            continue
        number = int(item["number"])
        refs = gh.task_refs(item)
        if refs & affected:
            candidates.add(number)
            print(f"검토 후보 #{number} · 근거 {', '.join(sorted(refs & affected))}")
        if not refs or refs - graph.keys():
            print(f"연결 확인 필요 #{number} · 근거 누락 또는 알 수 없는 ID")
        deps[number] = set(item.get("blocked_by", []))
    downstream = impact(deps, candidates) - candidates
    for number in sorted(downstream):
        linked = sorted(deps[number] & (candidates | downstream))
        print(f"검토 후보 #{number} · 선행 업무", *(f"#{n}" for n in linked))


def usage(graph, ids, issues, pulls):
    model.require(ids, "활용도를 확인할 ID가 필요합니다")
    for key in ids:
        reached = impact(graph, scope(graph, [key]))
        adopted = sorted(k for k in reached - {key} if k.startswith(("PR-", "D-")))
        print(key, f"인용 결정 {len(adopted)}건", *adopted, "· PR 미조회" if pulls is None else "")
        if issues is None:
            print("업무 미조회")
            continue
        tasks = sorted({int(item["number"]) for item in issues
                        if "pull_request" not in item and gh.task_refs(item) & reached})
        print(f"인용 업무 {len(tasks)}건", *(f"#{n}" for n in tasks))


def changes(root, base, docs, graph):
    """Compare parsed values. Keep removed dependencies for this review only."""
    model.require(re.fullmatch("[0-9a-f]{40}", base), "비교 기준 커밋 SHA 확인 필요")
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=root, text=True)
    repo_prefix = git("rev-parse", "--show-prefix").rstrip("\n")
    def previous(path):
        return git("show", f"{base}:{repo_prefix}{path}")
    old = set(git("ls-tree", "-r", "--name-only", "-z", base, "--",
                  "sources", "knowledge", "ontology.json").split("\0"))
    for path in old:
        if re.fullmatch(r"(?:knowledge/K-|sources/S-)[0-9]{3,}\.(?:json|md)", path):
            model.require(Path(path).stem in docs, f"기록 삭제 확인 필요 {path}")
    changed = set()
    for key, data in docs.items():
        prefix = FOLDERS[key[0]]
        path = f"{prefix}/{key}" + (".md" if key.startswith("S") else ".json")
        if path not in old:
            changed.add(key)
            continue
        body = previous(path)
        if isinstance(data, str):
            if body != data:
                changed.add(key)
                for edge in model.source_edges(key, body, historical=True):
                    if edge.target in graph:
                        for ref in scope(graph, [edge.target]):
                            graph[ref].add(key)
            continue
        before = model.parse(body)
        fields = before.pop("properties")
        if before != {k: v for k, v in data.items() if k != "properties"}:
            changed.add(key)
            for name, refs in before["relations"].items():
                if name in ("supersedes", "contradicts", "invalidates"):
                    for target in refs:
                        for ref in scope(graph, [target]):
                            if ref in graph:
                                graph[ref].add(key)
        model.require(fields.keys() <= data["properties"].keys(), f"{key} 속성 삭제 확인 필요")
        for name, value in data["properties"].items():
            if value != fields.get(name):
                changed.add(f"{key}.{name}")
    if "ontology.json" in old:
        previous_schema = model.parse(previous("ontology.json"))
        current = model.parse((root / "ontology.json").read_text(encoding="utf-8"))
        for key, obj in docs.items():
            if isinstance(obj, str):
                continue
            kind = obj["type"]
            if previous_schema["types"].get(kind) != current["types"][kind] or any(
                previous_schema["relations"].get(name) != current["relations"].get(name)
                for name in obj["relations"]
            ):
                changed.add(key)
    return changed


def render(graph, edges, issues):
    tasks = {int(t["number"]): t for t in issues or [] if "pull_request" not in t}
    print("```mermaid\nflowchart LR")
    nodes = {key: f"N{i}" for i, key in enumerate(sorted(graph))}
    for key, node in nodes.items():
        print(f'    {node}["{key}"]')
        if "." in key:
            print(f'    {nodes[key.split(".")[0]]} -->|속성| {node}')
        if key.startswith(("PR-", "D-", "M-")):
            label = "목표 근거" if key.startswith("M-") else "판단 근거"
            for ref in sorted(graph[key]):
                print(f'    {nodes[ref]} -->|{label}| {node}')
    for start, kind, end in sorted(edges):
        print(f'    {nodes[start]} -->|{model.LABELS.get(kind, kind)}| {nodes[end]}')
    for number, task in sorted(tasks.items()):
        print(f'    T{number}["Issue #{number}"]')
        for ref in sorted(gh.task_refs(task) & graph.keys()):
            label = "목표에 속한 업무" if ref.startswith("M-") else "업무 근거"
            print(f'    {nodes[ref]} -->|{label}| T{number}')
        for prior in sorted(set(task.get("blocked_by", [])) & tasks.keys()):
            print(f'    T{prior} -->|선행| T{number}')
    print("```")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["lint", "impact", "graph", "usage"])
    parser.add_argument("ids", nargs="*")
    project = parser.add_mutually_exclusive_group()
    project.add_argument("--demo", action="store_true")
    project.add_argument("--factory", action="store_true")
    project.add_argument("--project", type=Path)
    parser.add_argument("--issues", type=Path)
    parser.add_argument("--pulls", type=Path)
    parser.add_argument("--proposal-event", type=Path, help="Validate a PR event without adopting it")
    parser.add_argument("--github", metavar="OWNER/REPO")
    parser.add_argument("--base", help="Compare with a full commit SHA")
    args = parser.parse_intermixed_args()
    root = DEMO if args.demo else FACTORY if args.factory else args.project or project_root()
    docs, edges = model.records(root)
    graph = model.dependencies(docs, edges, citations_only=args.action == "usage")
    if args.proposal_event:
        pr = json.loads(args.proposal_event.read_text(encoding="utf-8"))["pull_request"]
        if project_pull(root, pr, graph):
            for proposal in gh.decision_refs(pr, graph):
                print("검토 중인 결정", proposal)
        else:
            print("실습 예제의 결정 근거 검증 완료")
    if args.github:
        model.require(not (args.issues or args.pulls or args.demo or args.factory), "GitHub와 파일 입력 중 한 가지 선택")
        issues, pulls = gh.github(args.github, args.action == "usage")
    else:
        def rows(path, filename):
            path = path or (root / filename if args.demo or args.factory else None)
            return json.loads(path.read_text(encoding="utf-8")) if path else None
        issues, pulls = rows(args.issues, "issues.json"), rows(args.pulls, "pulls.json")
    if pulls is not None:
        pulls = [pr for pr in pulls if pr.get("merged_at") and pr["base"]["ref"] == gh.DEFAULT_BRANCH
                 and project_pull(root, pr, graph)]
    objectives = gh.attach(graph, root, pulls, issues)
    for key, goal in sorted(objectives.items()):
        description = goal.get("description") or ""
        missing = [h for h in ("배경", "성공 기준", "근거") if not model.section(description, h)]
        if missing:
            print(f"목표 확인 필요 {key} · 누락", *missing)
        refs = gh.evidence(description)
        if not refs or refs - graph.keys():
            print(f"목표 확인 필요 {key} · 근거 누락 또는 알 수 없는 ID", *sorted(refs - graph.keys()))
    if args.action == "lint":
        print(f"구조 검사 통과 · 기록 {len(docs)}개 · 관계 {len(edges)}개")
        for item in issues or []:
            if "pull_request" in item or item.get("state") != "open":
                continue
            goal = item.get("milestone")
            if not goal or goal.get("state") != "open":
                print(f"목표 연결 확인 #{item['number']} · 미지정 또는 닫힌 목표")
        for edge in sorted(edges):
            if edge.kind in ("contradicts", "supersedes", "invalidates"):
                print("적용 범위 검토", *edge)
    elif args.action == "usage":
        usage(graph, args.ids, issues, pulls)
    elif args.action == "graph":
        render(graph, edges, issues)
    else:
        changed = set(args.ids)
        if args.base:
            changed.update(changes(root, args.base, docs, graph))
        elif not changed:
            parser.error("변경 ID 또는 --base가 필요합니다")
        report(graph, changed, issues)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
