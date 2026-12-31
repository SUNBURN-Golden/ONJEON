# 리허설 과제의 필수 시험

[사전 점검](preflight.md)은 세 기록의 형식과 값이 일치하는지 검사한다. 아래 필수 시험은 같은 검사에 실제 배포 이력과 별도 검토자가 고정한 파일 해시를 대조한다. 명령은 기록을 읽기만 한다.

```sh
python3 -I tools/task_test_coverage.py --task T-OP-11
python3 -I tools/task_test_coverage.py --task T-OP-07
python3 -I -m unittest discover -s tools/rehearsal
```

첫 두 명령은 기록이 없으면 실패한다. 마지막 명령은 기록 부재·변조를 검출하는 대조 시험이다. 로컬 Next 실행, Flutter 위젯 시험이나 에셋 묶음, 모의 관통 시험은 배포 증거로 사용할 수 없다.

## 배포와 독립 검토 기록

경로는 `docs/release-readiness/evidence/` 기준이다. 공급자 계정, 비밀값, 개인 정보, 사용자 입력 원문을 포함하지 않는다.

- `T-OP-11/deployment.json`은 사전 점검의 배포·롤백·화면 명세에 `origin=pipeline`, `deployment_id`, `deployed_at`을 포함한다. `web.runtime=next`는 배포한 Next 서버를, `mobile.runtime=installed_app`은 설치한 앱을 관찰했음을 뜻한다. 개발 서버나 정적 파일을 이 값으로 표시하면 안 된다.
- 각 과제의 `audit.json`은 기록과 독립적으로 검토한 사람이 작성한다. `task`는 디렉터리와 같은 과제 ID, `environment`는 `rehearsal`, `origin`은 `pipeline`이다. 검토 결과 `verdict=pass`, 검토 시각 `reviewed_at`, 공통 배포 식별자 `deployment_id`를 대조한다. 시각은 시각대가 있는 ISO 8601 값이다.
- `sha256` 객체는 검토한 파일 이름을 키로, 파일 바이트의 SHA-256 소문자 64자리 값을 값으로 쓴다. T-OP-11은 `deployment.json`, T-OP-07은 `days.json`과 `surfaces.json`을 검토한다.
- T-OP-11의 `audit.json`에는 배포 커밋의 `docs/decisions/<decision_ref>.md`를 가리키는 `decision_ref`와 그 파일의 `decision_sha256`도 필요하다. [DEC-D-03](../decisions/DEC-D-03.md)은 S2 실측 뒤 환경 결정을 요구한다. 스테이징 환경을 실제로 결정한 후속 기록을 검토해야 한다.

## 네 주 운영과 화면 관찰

`T-OP-07/days.json`의 관찰은 배포 후 하루 전체를 관찰할 수 있는 한국 날짜에 시작한다. 검토 시각까지 28일이 모두 지났는지, 매일 활동이 있었는지, 중요 오류가 0건인지 확인한다.

`T-OP-07/surfaces.json`은 배포 명세의 화면과 상태를 빠짐없이 담는다. 웹 공개 경로는 후보 커밋의 `apps/web/app/(public)` 아래 페이지, 앱 경로는 `AppPaths`의 경로 문자열을 기준으로 대조한다. 앱의 자료 화면은 준비 완료와 일곱 상태를 모두 관찰한다. 접근성 이름, 응답 조립 문구, 배포 문구도 같은 릴리스에서 수집한다.

## 검토 범위

이 검사는 검토자가 고정한 기록의 일치 여부를 확인한다. 결정 권한, 검토자 독립성, 실제 배포와 복구, 영수증의 진위, 화면 목록의 완전성, 이미지와 문장의 의미는 사람이 별도로 검토한다. 특히 경로에 없는 모달과 중첩 화면, 준비 상태만 있는 정적 화면의 분류는 배포 명세와 실제 화면을 대조해야 한다. 다섯 축 중간 평가 공개와 출시 관문은 별도로 남는다.
