"""Rebuild/check the T-CT-09 evidence inventory. No vocabulary or schema writes."""
from collections import defaultdict
import argparse
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[3]
SCHEMAS = ROOT / "packages/schemas"
CODEGEN = SCHEMAS / "codegen"
OUTPUT = ROOT / "docs/release-readiness/evidence/T-CT-09/inventory.md"
SPEC = ROOT / "docs/blueprint/proposals/설계검토_결과"
sys.path.insert(0, str(CODEGEN))
import schema_model as sm  # noqa: E402

# Human review, separate from the observed fixture samples and schema descriptions.
# An example value is not an authorization for a closed set.
REVIEW = {
    "blocked_reason": ("02 §1.7, packages/twin-runtime/src/resolve.rs",
                       "BlockReason의 코드와 공개·개인 시나리오 양쪽의 차단 사유를 함께 유지한다."),
    "chain_level": ("02 §2.4·§6.1, docs/BLUEPRINT.md §5.2",
                    "02 §2.4의 열거에는 premium이 빠졌다. 가격 관측 단계의 포함 여부를 명시해야 한다."),
    "dependency_producer": ("02 §1.6 D1", "결론을 만든 기능이 기록한다. compose가 출처를 추측하지 않는다."),
    "dependency_state": ("02 §1.6 D2–D5, §2.4",
                         "partial은 제외 계약을 보존한다. 의존 미확인은 held로 유지한다."),
    "detail_layer": ("02 §2.4 CoverageDetail, R07", "표시 순서와 layers[1]의 결론을 뒤집는 제외를 유지한다."),
    "judged_by": ("02 §2.4·C-08, packages/twin-runtime/src/input_stage.rs",
                  "규칙의 네 판정 주체와 결과 예시 input_stage의 관계가 미확정이다. 자동 치환하지 않는다."),
    "line_kind": ("02 §2.4, common.schema.json ViewLine",
                  "면책·감액·정의상 제외는 예시다. 행 종류의 전체 코드와 표시 문구가 필요하다."),
    "not_comparable_reason": ("02 §2.3·§2.4 CompareView, services/api/src/public/comparisons/mod.rs",
                              "비교 거절 사유 목록이 열려 있다. API의 terms_missing 등 기존 코드의 의미와 범위를 먼저 확정한다."),
    "overlap_state": ("02 §1.6 D2–D5", "미확인 값과 영향 범위 미확인을 분리한다. 누락을 확정으로 간주하지 않는다."),
    "package_binding": ("docs/data/PREMIUM_DATA_CONTRACT.md, DEC-O04, services/knowledge/premium/lib.rs",
                        "코드 none과 관측 누락은 다르다. source_bundle의 가격을 구성원에게 배분하지 않는다."),
    "payment_cycle": ("docs/data/PREMIUM_DATA_CONTRACT.md, DEC-O04, packages/schemas/src/checks.rs",
                      "주기 전체 목록이 열려 있다. annual_over_12는 연납의 파생 표시다. 월납 가격으로 쓰지 않는다."),
    "plan_tab": ("docs/design/화면_조작_설계서.md §4.3", "현재 유지와 보완안 탭의 기존 코드를 유지한다."),
    "statement_kind": ("02 §1.5·§2.4 NeedResult", "사실·기준·가정·계산·미확인의 근거 요건을 공개·개인 양쪽에서 유지한다."),
    "value_kind": ("02 §1.2, docs/data/DATA_PIPELINE_CONTRACT.md §4",
                   "상한과 계약자가 선택하는 금액을 확정액으로 바꾸지 않는다. amount_form과 구분한다."),
}
PROMOTED = {"contract_effect", "contract_effect_kind"}
OPEN = {"judged_by", "line_kind", "not_comparable_reason", "payment_cycle"}


def read(path):
    return path.read_text(encoding="utf-8")


def observed(model):
    """Follow the typed fixture path. Identically named keys on other objects do not count."""
    samples = defaultdict(lambda: defaultdict(set))

    def walk(name, obj, filename):
        if not isinstance(obj, dict):
            raise ValueError(f"{filename} does not contain a {name} object")
        for field in model.structs[name].fields:
            if field.name not in obj or obj[field.name] is None:
                continue
            t, values = field.type, [obj[field.name]]
            while t.item is not None:
                values = [child for value in values for child in (value.values() if t.kind == "map" else value)]
                t = t.item
            for value in values:
                if t.kind == "ref":
                    walk(t.name, value, filename)
                elif t.pending_axis or t.name in PROMOTED:
                    samples[f"{name}.{field.name}"][value].add(filename)

    for fixture in sorted((CODEGEN / "tests/fixtures").glob("*.fixture.json")):
        walk(fixture.name.split(".")[0], json.loads(read(fixture)), fixture.name)
    return samples


def codes(values):
    return ", ".join(f"`{v}`" for v in sorted(values)) or "—"


def check_price_samples(model):
    premium = model.structs["PremiumObservation"]
    samples = CODEGEN / "tests/fixtures"
    raw = json.loads(read(samples / "PremiumObservation.raw.fixture.json"))
    full = json.loads(read(samples / "PremiumObservation.full.fixture.json"))
    for axis in ("payment_cycle", "package_binding"):
        field = next(f for f in premium.fields if f.name == axis)
        if field.required or field.type.pending_axis != axis:
            raise ValueError(f"Raw premium must allow missing {axis}")
        if axis in raw or axis not in raw["missing_dimensions"] or raw["comparison_eligible"]:
            raise ValueError(f"Expected an explicit raw premium gap for {axis}")
        if not full.get(axis) or axis in full["missing_dimensions"]:
            raise ValueError(f"Expected a concrete premium sample for {axis}")
    service = read(ROOT / "services/knowledge/premium/lib.rs")
    binding = re.search(r"row\.package_binding\.as_deref\(\),\s*Some\(([^)]*)\)", service)
    if not binding:
        raise ValueError("Review binding comparison behavior")
    return re.findall(r'"([a-z_]+)"', binding.group(1))


def report():
    model = sm.build_model()
    task = next(t for t in json.loads(read(SPEC / "tasks.json"))["tasks"] if t["id"] == "T-CT-09")
    if set(task["vocabulary_axes"]) != set(REVIEW) | PROMOTED:
        raise ValueError("T-CT-09 scope changed. Review the inventory.")
    by_axis = defaultdict(list)
    for st in model.structs.values():
        for field in st.fields:
            t = field.type
            while t.item is not None:
                t = t.item
            axis = t.pending_axis or (t.name if t.kind == "enum" and t.name in PROMOTED else None)
            if axis:
                if (axis in PROMOTED) != (t.kind == "enum"):
                    raise ValueError(f"Recheck promotion status for {axis}")
                by_axis[axis].append((f"{st.name}.{field.name}", st.file, field))
    if set(by_axis) != set(task["vocabulary_axes"]) or set(REVIEW).intersection(model.axes):
        raise ValueError("Pending schema fields, existing vocabulary and task scope disagree")
    version = re.search(r'^version = "([^"]+)"', read(SCHEMAS / "Cargo.toml"), re.M).group(1)
    samples = observed(model)
    bindings = check_price_samples(model)
    pending = sum(len(by_axis[key]) for key in REVIEW)
    lines = [
        "# T-CT-09 계약 어휘 근거 조사", "",
        f"계약 {version}, 어휘 {model.vocabulary_version}. 대기 {len(REVIEW)}축 {pending}필드. "
        "계약 효과 2축은 DEC-CANON-AUDIT7-CONTRACT-EFFECT로 1.11.0에서 승격됐다.", "",
        "상태는 보류다. 대기 축 전체에 대한 정본 변경 승인 기록이 없다. BLUEPRINT §10.2에 따라 "
        "축과 값의 근거, 기존 전송값 매핑 및 화면 문구를 명시한 canon_change_approval, 단독 변경·즉시 감리·독립 검토·사용자 병합 지시가 필요하다. "
        "이미 승인된 두 축의 결정을 나머지 축으로 확대할 수 없다.", "",
        "## 필드별 전송값", "",
        "스키마 경로는 `packages/schemas/json/`, 예시 경로는 `packages/schemas/codegen/tests/fixtures/` 기준이다. "
        "예시는 유형을 따라 읽은 합성 전송 자료다. — 표시는 해당 유형의 예시가 없다. 선택 필드의 생략과 null 허용은 별도다.", "",
        "| 축 | 필드 | 스키마 | 필수성 | null | 예시 전송값 |",
        "|---|---|---|---|---|---|",
    ]
    for axis, rows in sorted(by_axis.items()):
        for name, schema, field in sorted(rows):
            required = "필수" if field.required else "선택"
            nullable = "허용" if field.type.nullable else "금지"
            lines.append(f"| `{axis}` | `{name}` | {schema} | {required} | {nullable} | {codes(samples[name])} |")
    lines += ["", "## 정본 근거와 미해결 항목", "",
              "02는 `docs/blueprint/proposals/설계검토_결과/02_구현계약.md`다. "
              "설명의 열거는 후보 근거이며 대기 필드는 문자열 형식만 제한한다. 결정 기록은 `docs/decisions/`에 있다.", "",
              "| 축 | 근거 | 설명상의 후보 또는 승격 코드 | 판정 | 검토 사항 |", "|---|---|---|---|---|"]
    for axis, rows in sorted(by_axis.items()):
        if axis in PROMOTED:
            source = "DEC-CANON-AUDIT7-CONTRACT-EFFECT"
            values = [v["code"] for v in model.axes[axis].values]
            status, gap = "승격", "kind에 맞는 효과 필드만 전송한다."
        else:
            source, gap = REVIEW[axis]
            status = "열린 목록" if axis in OPEN else "승인 대기"
            values = set()
            if axis not in OPEN:
                for _, _, field in rows:
                    values.update(re.findall(r"[a-z][a-z0-9_]*", field.description.split(" (")[0].split(".")[0]))
                if not values:
                    raise ValueError(f"No documented candidates for {axis}")
                if axis == "package_binding" and values != set(bindings):
                    raise ValueError("Package binding documentation and service comparison codes differ")
        lines.append(f"| `{axis}` | {source} | {codes(values)} | {status} | {gap} |")
    lines.extend(["", "## 생성자와 시험에서 추가로 확인한 코드", ""])
    for axis, file, enum in [
        ("blocked_reason", "resolve.rs", "BlockReason"),
        ("judged_by", "input_stage.rs", "JudgedBy"),
    ]:
        path = ROOT / "packages/twin-runtime/src" / file
        values = re.findall(rf'{enum}::\w+\s*=>\s*"([a-z_]+)"', read(path))
        if not values:
            raise ValueError(f"No producer codes found in {file}")
        lines.append(f"- `{axis}`의 {enum} 선언은 {codes(values)}다. 모든 코드가 실행되었다는 뜻은 아니다.")
    lines += [
        "- `services/scenario-api/src/lib.rs`는 판정 주체와 차단 사유를 as_str()로 전달한다.",
        f"- `services/knowledge/premium/lib.rs`의 묶음 비교 대상 코드는 {codes(bindings)}다.",
        "- `PremiumObservation.raw.fixture.json`의 payment_cycle과 package_binding은 생략됐고 missing_dimensions에 표시됐다. 원시 가격을 보존하며 비교 자격은 꺼진다.",
        "- `packages/schemas/src/tests.rs`의 payment_cycle 전송 예는 annual, monthly다. 조건 하위 키와 최상위 누락 표시는 구별한다.",
        "", "## 예시별 출처", "",
    ]
    for field, values in sorted(samples.items()):
        for value, files in sorted(values.items()):
            lines.append(f"- `{field}`의 `{value}`는 {codes(files)}에 있다.")
    lines += ["", "## 재현", "", "저장소 루트에서 `python3 -I tools/task_tests/T-CT-09/audit.py`로 대조한다. "
              "`--write`는 이 조사표만 다시 쓴다. 실행 결과와 범위는 같은 디렉터리의 `offline.log`를 참조한다."]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true")
    options = parser.parse_args()
    text = report()
    if options.write:
        OUTPUT.write_text(text, encoding="utf-8")
    if read(OUTPUT) != text:
        raise SystemExit("T-CT-09 evidence inventory differs from the current schema or sample values")
    print("T-CT-09 inventory matches. Pending vocabulary decisions remain open.")
