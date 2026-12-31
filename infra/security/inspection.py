"""Run only offline checks. Serialize observations, never captured output or external configuration."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
RECORD = ROOT / "docs/release-readiness/evidence/T-OP-06/inspection.json"

# Threats from part 3 §53. A passing check is evidence only for its stated scope.
OPEN = {
    "user_documents": "운영 저장소 암호화, 데이터 최소화 및 접근 이력의 실제 점검 필요",
    "parser": "실제 격리 컨테이너의 망 차단, 자원 제한, 주입 방어와 도구 권한 확인 필요",
    "release": "서명된 manifest와 승인 정책, 변경 감사 경로의 실환경 검증 필요",
    "app": "토큰 수명, 기기 보안 저장소, 인증서 정책 및 변조 기기 제한 점검 필요",
    "ai": "공급자 보존·학습 계약, 실제 설정과 유전체 원본 전송 차단 검토 필요",
    "collection": "실제 출처별 허용 호스트, 호출 간격, 자동 중단 운영 기록 필요",
    "transport": "배포 경계마다 TLS 검증 필요",
    "secrets_management": "운영 비밀 관리자와 권한·교체 정책 확인 필요",
    "dependencies": "최신 취약점 데이터베이스를 사용한 전체 검사 필요",
    "build": "서명 빌드와 배포 검증 기록 필요",
    "access": "운영 계정 RBAC와 관리자 2단계 인증 확인 필요",
    "backup": "운영 백업 암호화, 보존·파기 및 전 데이터 복구 검증 필요",
}


def output(command):
    result = subprocess.run(command, cwd=ROOT, text=True, capture_output=True, timeout=600)
    if result.returncode:
        raise ValueError("check failed: " + " ".join(command))
    return result.stdout, result.stderr


def collect():
    restore = ["bash", "infra/security/restore.sh"]
    sandbox = ["python3", "-I", "-m", "unittest", "discover", "-s",
               "services/docproc/tests", "-p", "test_sandbox.py"]
    privacy = ["cargo", "test", "--offline", "--locked", "-p", "onjeon-personal",
               "--test", "leak", "--", "--format", "pretty", "--color", "never"]
    lines = output(restore)[0].splitlines()
    if lines != [
        "PASS snapshot mutation rejected",
        "PASS restore isolated until post-backup deletion replay",
        "PASS survivor restored and deleted profile late write refused",
        "PASS public roles still denied access",
    ]:
        raise ValueError("incomplete recovery")
    sandbox_summary = output(sandbox)[1]
    if not re.search(r"\bRan 6 tests in [0-9.]+s\s+OK\s*\Z", sandbox_summary):
        raise ValueError("incomplete sandbox controls")
    log = output(privacy)[0]
    cases = sorted(re.findall(r"^test (leak_[a-z0-9_]+) \.\.\. ok$", log, re.M))
    if len(set(cases)) != 8 or "test result: ok. 8 passed; 0 failed; 0 ignored;" not in log:
        raise ValueError("incomplete privacy controls")
    files = ["infra/security/restore.sh", "infra/security/inspection.py",
             "services/docproc/tests/test_sandbox.py", "services/docproc/tests/network_probe.py",
             "services/docproc/tests/container_network.py", "infra/db/personal/apply.sh"]
    for pattern in ("infra/db/personal/*.sql", "services/personal/tests/leak/**/*.rs",
                    "services/personal/src/**/*.rs"):
        files.extend(sorted(str(p.relative_to(ROOT)) for p in ROOT.glob(pattern)))
    return {
        "scope": "offline-synthetic",
        "source_sha256": {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in files},
        "observations": [
            {"command": restore, "controls": ["backup", "access"], "results": lines},
            {"command": sandbox, "controls": ["parser"], "results": ["6 probe control tests passed"]},
            {"command": privacy, "controls": ["user_documents", "ai"], "results": cases},
        ],
        "unresolved": OPEN,
    }


def run():
    report = json.dumps(collect(), ensure_ascii=False, indent=2) + "\n"
    if sys.argv[1:] == ["--record"]:
        RECORD.write_text(report, encoding="utf-8")
    elif sys.argv[1:] != ["--verify"]:
        raise ValueError("use --record or --verify")
    if not RECORD.is_file() or RECORD.is_symlink() or RECORD.read_bytes() != report.encode():
        raise ValueError("missing, stale or edited inspection record")
    print("PASS offline recovery, parser controls and isolation evidence")
    print(f"OPEN {len(OPEN)} operational checks")


if __name__ == "__main__":
    try:
        run()
    except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
        raise SystemExit(str(exc))
