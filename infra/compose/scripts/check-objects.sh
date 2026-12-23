#!/bin/sh
# 자기 영역의 자격으로 실행한다. 원본 표본 생성과 정리만 공개 관리 신원이 맡는다.
set -eu
export AWS_MAX_ATTEMPTS=2
s3api() { aws --cli-connect-timeout 5 --cli-read-timeout 30 s3api "$@"; }

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
key="smoke/${tmp##*/}"
fail=0

# AWS CLI가 보고한 S3 오류 코드만 인정한다. 연결 실패나 오류 본문의 숫자는 거부로 세지 않는다.
expect_error() {
  codes="$1"; label="$2"; shift 2
  if out="$(s3api "$@" 2>&1)"; then
    echo "FAIL 거부되어야 함: $label"; fail=1
  elif printf '%s\n' "$out" | grep -qE "^(aws: \[ERROR\]: )?An error occurred \(($codes)\) when calling the [[:alnum:]]+ operation:"; then
    echo "ok   거부: $label"
  else
    echo "FAIL 예상한 S3 오류가 아님: $label"; fail=1
  fi
}
expect_denied() { expect_error 'AccessDenied|Forbidden|403' "$@"; }

put_get() {
  bucket="$1"
  printf 'synthetic smoke object for %s at %s\n' "$bucket" "$key" >"$tmp/sent"
  s3api put-object --bucket "$bucket" --key "$key" --body "$tmp/sent" >/dev/null
  s3api get-object --bucket "$bucket" --key "$key" "$tmp/received" >/dev/null
  expected="$(sha256sum <"$tmp/sent")"
  actual="$(sha256sum <"$tmp/received")"
  [ "$actual" = "$expected" ] || { echo "FAIL $bucket object content mismatch" >&2; exit 1; }
  echo "ok   $bucket put/get (bytes match)"
  s3api delete-object --bucket "$bucket" --key "$key" >/dev/null
}

check_bucket_permissions() {
  visible="$(s3api list-buckets --query 'Buckets[].Name' --output text)"
  if [ "$(printf '%s\n' "$visible" | tr '\t' '\n' | sort)" = "$(printf '%s\n' "$@" | sort)" ]; then
    echo "ok   $AWS_ENDPOINT_URL lists only $*"
  else
    echo "FAIL $AWS_ENDPOINT_URL did not list exactly $*" >&2; fail=1
  fi
  denied_bucket="zz-denied-$(printf '%s' "${tmp##*/}" | tr '[:upper:].' '[:lower:]-')"
  expect_denied "$AWS_ENDPOINT_URL bucket creation by the app identity (403)" create-bucket --bucket "$denied_bucket"
}

raw_probe() {
  raw="$1"
  raw_key="$2"
  probe_id="${raw_key#smoke/raw-}"
  case "$probe_id" in *[!0123456789abcdef]*) exit 1 ;; esac
  [ "$raw_key" = "smoke/raw-$probe_id" ] && [ "${#probe_id}" -eq 24 ] || exit 1
  printf 'original probe\n' >"$tmp/original"
  printf 'replacement probe\n' >"$tmp/replacement"
}

case "${1:-}" in
  raw-admin)
    [ "$#" -eq 3 ] || exit 1
    raw_probe "$2" "$3"
    s3api put-object --bucket "$raw" --key "$raw_key" --body "$tmp/original" --if-none-match '*' >/dev/null
    echo "ok   공개 관리 신원의 원본 조건부 생성"
    expect_error 'PreconditionFailed|412' "공개 관리 신원의 원본 조건부 재쓰기(412)" \
      put-object --bucket "$raw" --key "$raw_key" --body "$tmp/replacement" --if-none-match '*'
    ;;
  public)
    [ "$#" -eq 3 ] || exit 1
    raw_probe "$2" "${ONJEON_RAW_PROBE_KEY:-}"
    expect_denied "공개 영역 신원의 원본 무조건 덮어쓰기(403)" \
      put-object --bucket "$raw" --key "$raw_key" --body "$tmp/replacement"
    expect_denied "공개 영역 신원의 새 원본 조건부 생성(403)" \
      put-object --bucket "$raw" --key "$raw_key-x" --body "$tmp/original" --if-none-match '*'
    expect_denied "공개 영역 신원의 원본 삭제(403)" delete-object --bucket "$raw" --key "$raw_key"
    s3api get-object --bucket "$raw" --key "$raw_key" "$tmp/readback" >/dev/null
    expected="$(sha256sum <"$tmp/original")"
    actual="$(sha256sum <"$tmp/readback")"
    if [ "$actual" = "$expected" ]; then
      echo "ok   공개 영역 신원이 읽은 원본의 SHA-256 일치"
    else
      echo "FAIL 공개 영역 신원이 읽은 원본이 바뀌었다" >&2; fail=1
    fi
    visible="$(s3api list-objects-v2 --bucket "$raw" --prefix "$raw_key" --query 'Contents[].Key' --output text)"
    if [ "$visible" = "$raw_key" ]; then
      echo "ok   공개 영역 신원이 원본 시험 키를 목록에서 찾는다"
    else
      echo "FAIL 원본 목록에 예상한 시험 키가 없다" >&2; fail=1
    fi
    put_get "$3"
    check_bucket_permissions "$2" "$3"
    ;;
  private)
    [ "$#" -eq 2 ] || exit 1
    put_get "$2"
    check_bucket_permissions "$2"
    ;;
  raw-cleanup)
    [ "$#" -eq 3 ] || exit 1
    raw_probe "$2" "$3"
    s3api delete-object --bucket "$raw" --key "$raw_key" >/dev/null
    s3api delete-object --bucket "$raw" --key "$raw_key-x" >/dev/null
    ;;
  *) exit 1 ;;
esac
exit "$fail"
