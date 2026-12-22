"""Build a self-contained viewer from validated project records."""
import argparse
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if __name__ == "__main__":
    sys.path.insert(0, str(HERE.parent))
from engine import github_links as gh, relations as model, wiki


def snapshot(root, name, issues=None, pulls=None, *, sample=False):
    docs, edges = model.records(root)
    graph = model.dependencies(docs, edges)
    if pulls is not None:
        pulls = [pr for pr in pulls if pr.get("merged_at") and pr["base"]["ref"] == gh.DEFAULT_BRANCH
                 and wiki.project_pull(root, pr, graph)]
    objectives = gh.attach(graph, root, pulls, issues)
    schema = model.parse((root / "ontology.json").read_text(encoding="utf-8"))
    label_file = root / "labels.json"
    labels = {}
    if label_file.exists():
        model.require(not label_file.is_symlink(), "표시 이름 경로 확인")
        labels = model.parse(label_file.read_text(encoding="utf-8"))
        model.require(isinstance(labels, dict) and all(map(model.string, labels.values())), "표시 이름 확인")
    nodes, links = [], []

    def add(key, kind, title, **info):
        nodes.append(dict(id=key, kind=kind, title=title, short=labels.get(key), **info))

    def link(start, end, label):
        links.append([start, end, label])

    for key, doc in sorted(docs.items()):
        if isinstance(doc, str):
            title = re.search(r"^# (.+)$", doc, re.M)
            add(key, "source", title.group(1) if title else key,
                text=doc.partition("\n")[2].strip())
            continue
        kind = doc["type"]
        add(key, "entity", labels.get(key, labels.get(kind, kind)), type=kind,
            text=doc["scope"], date=doc["asOf"], confidence=doc["confidence"])
        for field, val in doc["properties"].items():
            prop = f"{key}.{field}"
            unit = schema["types"][kind][field].get("unit", "")
            add(prop, "field", labels.get(field, field), value=val, unit=unit, date=doc["asOf"])
            link(key, prop, "속성")
    for start, label, end in sorted(edges):
        link(start, end, labels.get(label, model.LABELS.get(label, label)))

    reasons: dict[str, str] = {}
    for pr in pulls or []:
        if pr.get("merged_at") and pr["base"]["ref"] == gh.DEFAULT_BRANCH:
            gh.decision_refs(pr, graph, descriptions=reasons)
    for key in sorted(graph):
        if key.startswith(("PR-", "D-")):
            add(key, "decision", reasons.get(key, key))
            for ref in sorted(graph[key]):
                link(ref, key, "판단 근거")

    for key, goal in sorted(objectives.items()):
        description = goal.get("description") or ""
        add(key, "objective", goal.get("title") or key, state=goal.get("state"),
            text=description, due=(goal.get("due_on") or "")[:10],
            missing=sorted(gh.evidence(description) - graph.keys()))
        for ref in sorted(graph[key]):
            link(ref, key, "목표 근거")

    tasks = {int(i["number"]): i for i in issues or [] if "pull_request" not in i}
    for number, issue in sorted(tasks.items()):
        key = f"#{number}"
        refs = gh.issue_refs(issue)
        add(key, "task", issue.get("title") or f"Issue {key}", state=issue.get("state", "open"),
            text=model.section(issue.get("body") or "", "완료 기준"),
            missing=sorted(refs - graph.keys()))
        for ref in sorted(refs & graph.keys()):
            link(ref, key, "업무 근거")
        if issue.get("milestone") is not None:
            link(gh.objective_id(issue["milestone"]), key, "목표에 속한 업무")
        blockers = set(issue.get("blocked_by", [])) & tasks.keys()
        for prior in sorted(blockers):
            link(f"#{prior}", key, "선행 업무")
    # Keep graph direction consistent with wiki.report, including closed-task boundaries.
    for number, issue in tasks.items():
        key = f"#{number}"
        graph[key] = set()
        if issue.get("state") == "open":
            graph[key].update(gh.task_refs(issue) & graph.keys())
            graph[key].update(f"#{n}" for n in issue.get("blocked_by", [])
                              if n in tasks and tasks[n].get("state") == "open")
    return dict(name=name, sample=sample, nodes=nodes, links=links,
                dependencies={k: sorted(graph[k]) for k in sorted(graph)})


def example(root, name):
    def read(filename):
        return json.loads((root / filename).read_text(encoding="utf-8"))
    return snapshot(root, name, read("issues.json"), read("pulls.json"), sample=True)


def bundle(projects):
    def asset(name):
        return (HERE / name).read_text(encoding="utf-8")
    # Project text must stay inert, including Markdown containing </script>.
    data = json.dumps(projects, ensure_ascii=False, allow_nan=False).replace("<", "\\u003c")
    return (asset("index.html").replace("/* STYLE */", asset("style.css"))
            .replace("/* SCRIPT */", asset("graph.js")).replace("/* DATA */", data))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--project", type=Path)
    cli.add_argument("--name")
    cli.add_argument("--output", type=Path, default=Path("dist/index.html"))
    cli.add_argument("--examples", action="store_true")
    cli.add_argument("--github")
    cli.add_argument("--issues", type=Path)
    cli.add_argument("--pulls", type=Path)
    args = cli.parse_args()
    root = (args.project or wiki.project_root()).resolve()
    if args.github:
        if args.issues or args.pulls:
            cli.error("GitHub 또는 로컬 파일 중 한 가지 입력을 선택하세요.")
        issues, pulls = gh.github(args.github)
    else:
        def read(path):
            return json.loads(path.read_text(encoding="utf-8")) if path else None
        issues, pulls = read(args.issues), read(args.pulls)
    name_file = root / "team-wiki-name.txt"
    title = args.name or ("공유 지식 시스템" if root == wiki.SYSTEM else root.name)
    if not args.name and name_file.is_file() and not name_file.is_symlink():
        title = name_file.read_text(encoding="utf-8").strip() or title
    projects = [snapshot(root, title, issues, pulls)]
    if args.examples:
        projects += [example(wiki.FACTORY, "스마트팩토리"), example(wiki.DEMO, "공간 예약")]
    model.require(args.output.suffix.lower() == ".html" and not args.output.is_symlink(),
                  "HTML 출력 경로를 확인하세요")
    html = bundle(projects)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(html, encoding="utf-8")
    print(args.output, [(p["name"], len(p["nodes"]), len(p["links"])) for p in projects])


if __name__ == "__main__":
    main()
