---
name: team-pull
description: 팀 작업 시작·재개, 새 산출물 착수, 관련 기준 변경과 완료 직전에 GitHub에서 새 검토 요청·회신과 업무 상태를 확인한다. 검토 요청 발송이나 재요청에도 사용한다.
---

# 팀 요청 확인

## 다시 조회할 때

시작·재개 때는 아래 목록을 읽는다. 작업 중에는 관련 변경을 발견할 때, 다른 산출물로 넘어갈 때와 완료 처리 직전에 요청 목록과 관련 PR·Issue·보드 상태를 갱신한다. 상시 폴링은 하지 않는다. 같은 SHA에서도 본문 수정, 새 질문과 재요청을 확인한다. 한 번 읽은 답변과 현재 결과가 같으면 게시와 사용자 알림을 반복하지 않는다.

새 요청이 있으면 질문의 근거와 대상 범위를 확인한다. 검증된 사실은 허용된 범위에서 원래 스레드에 회신한다. 근거 부족이나 정책 선택이 있으면 선택지와 영향만 사용자에게 묻는다. 외부 회신 권한이 없으면 초안으로 남긴다. 검토 요청만으로 담당 업무 전체를 중단하지 않는다.

## 접속 시 읽기

팀 저장소와 로그인 계정을 확인한다. 포크에서 작업하면 팀의 원본 저장소를 지정한다. GitHub MCP로 main SHA, 열린 PR의 요청 대상과 작성자, 열린 Milestone과 Issue별 목표·담당자를 끝까지 조회한다. CLI에서는 루트에서 다음 한 줄로 같은 목록을 얻는다.

```sh
sh .agents/skills/team-pull/scripts/pull.sh cryscham123/semiconduct_scheduling
```

다른 팀은 마지막 인수를 바꾼다. 목록은 현재 시점의 후보이다. 아래 순서로 필요한 본문과 연결을 읽는다. 예시의 번호는 실제 번호로 교체한다.

1. **받은 요청** — `review`와 자신이 속한 팀에 지정된 요청부터 본다. 팀 소속이 불명확하면 미확인으로 남긴다. 초안은 작성자가 명시한 피드백 범위만 살핀다. PR의 base, head SHA, diff, 본문, 대화, 정식 리뷰와 CI를 읽고 [검토 절차](../team-lint/SKILL.md)를 적용한다.
2. **내 제안** — `mine`의 변경 요청·질문과 미해결 스레드를 확인한다. 새 답변이 필요하면 원래 스레드에 답한다. 코드를 바꿨다면 해결한 지점과 새 SHA를 알려 같은 검토자에게 재요청한다.
3. **관련 제안과 업무** — `open`도 내 업무의 근거·산출물에 영향을 줄 때 검토한다. Projects의 AI Suggest 초안과 열린 Issue의 중복을 확인한다. 담당 Issue의 목표, 질문, 선행 업무, Projects 상태와 보류 원인을 확인한다. 목표가 없거나 닫혔다면 연결을 점검한다. Milestone 설명에서 성공 기준과 근거를 읽고 변경된 기준에 영향을 받는 업무를 대조한다. 보류 원인 PR은 열린 목록에 없어도 번호로 다시 조회한다. [업무 절차](../team-task/SKILL.md)에 따라 충돌이 남아 있는지 확인한다.

```sh
gh pr view 18 -R OWNER/REPO --json author,body,baseRefName,headRefOid,reviewRequests,reviews,comments,url
gh pr diff 18 -R OWNER/REPO
gh api --paginate repos/OWNER/REPO/pulls/18/reviews
gh api --paginate repos/OWNER/REPO/issues/18/comments
gh api --paginate repos/OWNER/REPO/pulls/18/comments
gh api repos/OWNER/REPO/milestones/7
gh issue view 12 -R OWNER/REPO --comments
gh project item-list "$NUMBER" --owner "$OWNER" --format json --limit 100
```

연결된 프로젝트 목록에서 이 팀의 보드 소유자 OWNER와 번호 NUMBER를 확인한다. 저장소와 Issue 번호를 함께 대조한다. totalCount가 조회 수보다 크면 추가 조회한다. 접근 오류·일부 조회는 미조회 항목을 밝힌다. 조회 실패를 빈 목록이나 진행 허가로 해석하지 않는다.

PR·Issue 번호를 조회한 저장소와 일치시키고 관련 스레드의 최신 답변까지 확인한다. 검토 활동을 물으면 기간 내 열린 PR과 닫힌 PR의 리뷰를 함께 조회한다. 검토자별 마지막 검토 시각, PR 링크와 검토 SHA를 제시한다. 같은 리뷰 ID는 한 번만 세고, 주체가 표시되지 않은 리뷰는 미분류로 남긴다. CI 실행자를 검토자로 집계하지 않는다.

## 요청과 회신

- 보낼 때는 영향받는 Issue 담당자, 관련 지식·코드의 최근 검토자 순으로 찾는다. 후보가 없으면 팀 내 검토 가능한 사람을 제안한다. 본인 PR을 스스로 승인하지 않는다.
- 공유 허용 범위와 발송 권한을 확인한 뒤 PR에 검토할 질문, 근거 ID, 영향 Issue, 현재 head SHA를 적고 GitHub의 **Reviewers**로 요청한다. 수신자가 지정됐는지 다시 읽는다. 일반 질문은 담당 Issue에서 처리한다. 별도 수신함이나 상태 파일을 만들지 않는다.
- 같은 SHA에 내 답변이 이미 있고 새로운 질문이나 재요청이 없으면 반복 게시하지 않는다. 재요청은 최신 변경과 기존 답변을 대조한다. 댓글 작성 뒤 검토 요청이 남을 수도 있다. 회신과 승인은 별개다.
- 미해결 사항 → 답변 대기 → 진행할 수 있는 업무 순으로 번호·이유와 링크를 짧게 보고한다. 외부 게시 권한이 없으면 답변 초안까지만 만든다. 단순 조회에서는 댓글, 승인, 상태를 변경하지 않는다.
