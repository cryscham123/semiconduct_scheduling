"""Read only the GitHub fields needed to join domain data to decisions and tasks."""
import json
import re
import subprocess
from typing import TYPE_CHECKING

if TYPE_CHECKING or __package__:
    from . import relations as model
else:
    import relations as model

DEFAULT_BRANCH = "main"
REF = r"(?:S-[0-9]{3,}|K-[0-9]{3,}(?:\.[a-zA-Z][a-zA-Z0-9_]*)?)"
DECISION = r"PR-[1-9][0-9]*/[a-z][a-z0-9-]*"
LEGACY = r"D-[0-9]{3,}"


def evidence(body):
    text = model.section(body or "", "근거")
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    return set(re.findall(rf"(?<![\w./-])(?:{REF}|{DECISION}|{LEGACY})(?![\w./-])", text, re.ASCII))


def objective_id(goal):
    number = goal["number"]
    model.require(type(number) is int and number > 0, "Milestone 번호 확인")
    return f"M-{number}"


def task_refs(issue):
    refs = issue_refs(issue)
    if issue.get("milestone") is not None:
        refs.add(objective_id(issue["milestone"]))
    return refs


def issue_refs(issue):
    return evidence(issue.get("body"))


def decision_refs(pr, graph, *, descriptions=None):
    """Each decision in a PR has a stable slug. Parsing alone does not adopt it."""
    result = {}
    body = model.section(pr.get("body") or "", "결정 근거")
    for line in re.sub(r"<!--.*?-->", "", body, flags=re.S).splitlines():
        if not line.strip():
            continue
        match = re.fullmatch(r"- ([a-z][a-z0-9-]*) *\| *([^|]+)\| *(.+)", line)
        if not match:
            raise ValueError(f"PR #{pr['number']} 결정 근거 형식 확인")
        slug, refs, reason = match.groups()
        key = f"PR-{int(pr['number'])}/{slug}"
        ids = {ref.strip() for ref in refs.split(",")}
        model.require(key not in result and reason.strip() and ids <= graph.keys()
                      and all(re.fullmatch(REF, ref) for ref in ids),
                      f"{key} 중복 또는 미등록 근거 확인")
        result[key] = ids
        if descriptions is not None:
            descriptions[key] = reason.strip()
    return result


def decisions(pulls, graph):
    result: dict[str, set[str]] = {}
    for pr in pulls:
        if pr.get("merged_at") and pr["base"]["ref"] == DEFAULT_BRANCH:
            result.update(decision_refs(pr, graph))
    return result


def historical(root, key):
    """Read the last tracked version of a pre-migration decision on demand."""
    model.require(re.fullmatch(LEGACY, key), "이전 결정 ID 확인")
    path = f"decisions/{key}.md"
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=root, text=True)
    sha = git("log", "-1", "--diff-filter=AM", "--format=%H", "--", path).strip()
    if not sha:
        return set()
    body = git("show", f"{sha}:{path}")
    return {ref for ref, _ in model.LINK.findall(model.section(body, "근거"))}


def attach(graph, root, pulls, issues):
    if pulls is not None:
        graph.update(decisions(pulls, graph))
    objectives: dict[str, dict] = {}
    for item in issues or []:
        if "pull_request" in item:
            continue
        refs = issue_refs(item)
        goal = item.get("milestone")
        if goal is not None:
            goal_id = objective_id(goal)
            model.require(objectives.setdefault(goal_id, goal) == goal, f"{goal_id} 내용이 달라 다시 조회하세요")
            refs.update(evidence(goal.get("description")))
        for key in refs:
            if re.fullmatch(LEGACY, key) and key not in graph:
                previous = historical(root, key)
                if previous and previous <= graph.keys():
                    graph[key] = previous
    for goal_id, goal in objectives.items():
        graph[goal_id] = evidence(goal.get("description")) & graph.keys()
    return objectives


def github(repo, include_closed=False):
    model.require(re.fullmatch(r"[A-Za-z0-9_-]+/[A-Za-z0-9_.-]+", repo), "GitHub 저장소명 확인")
    api = f"repos/{repo}"

    def pages(endpoint):
        output = subprocess.check_output(["gh", "api", "--paginate", f"{api}/{endpoint}"],
                                         text=True).strip()
        rows = []
        while output:
            page, end = json.JSONDecoder().raw_decode(output)
            model.require(isinstance(page, list), "GitHub 목록 응답 확인")
            rows.extend(page)
            output = output[end:].lstrip()
        return rows

    state = "all" if include_closed else "open"
    issues = []
    for row in pages(f"issues?state={state}&per_page=100"):
        if "pull_request" in row:
            continue
        item = {k: row[k] for k in ("number", "state", "body")}
        item["title"] = row.get("title", "")
        if row.get("milestone") is not None:
            goal = row["milestone"]
            item["milestone"] = {k: goal.get(k) for k in
                                 ("number", "title", "description", "due_on", "state")}
        item["blocked_by"] = []
        if not include_closed and row.get("issue_dependencies_summary", {}).get("blocked_by") != 0:
            blockers = pages(f"issues/{int(row['number'])}/dependencies/blocked_by?per_page=100")
            for other in blockers:
                if other["repository_url"].lower().endswith("/" + api.lower()):
                    item["blocked_by"].append(other["number"])
        issues.append(item)
    pulls = pages("pulls?state=closed&per_page=100")
    return issues, pulls
