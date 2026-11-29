#!/bin/sh
# 영역 간 권한과 원본 덮어쓰기 방지 확인(시험용). 임시 객체는 마지막에 관리 신원으로 지운다.
set -eu
scratch="$(mktemp -d "${TMPDIR:-/tmp}/onjeon-object-check.XXXXXXXX")"
trap 'rm -rf "$scratch"' EXIT
key="smoke/${scratch##*/}"
printf 'original probe\n' > "$scratch/original"
printf 'replacement probe\n' > "$scratch/replacement"
original_sha="$(sha256sum < "$scratch/original")"
fail=0

as() { # as <access> <secret> <aws args...>
  a="$1"; s="$2"; shift 2
  AWS_MAX_ATTEMPTS=2 AWS_ACCESS_KEY_ID="$a" AWS_SECRET_ACCESS_KEY="$s" aws --cli-connect-timeout 5 --cli-read-timeout 30 "$@"
}
expect_ok() { # expect_ok <label> <access> <secret> <aws args...>
  label="$1"; shift
  if as "$@" >/dev/null 2>&1; then echo "ok   허용: $label"; else echo "FAIL 허용되어야 함: $label"; fail=1; fi
}
# AWS CLI가 보고한 S3 오류 코드만 확인한다. 연결 실패나 오류 본문의 숫자는 거부로 세지 않는다.
expect_error() {
  codes="$1"; label="$2"; shift 2
  if out="$(as "$@" 2>&1)"; then
    echo "FAIL 거부되어야 함: $label"; fail=1
  elif printf '%s\n' "$out" | grep -qE "^(aws: \[ERROR\]: )?An error occurred \(($codes)\) when calling the [[:alnum:]]+ operation:"; then
    echo "ok   거부: $label"
  else
    echo "FAIL 예상한 S3 오류가 아님: $label"; fail=1
  fi
}
expect_denied() { expect_error 'AccessDenied|Forbidden|403' "$@"; }

AA="$S3_ADMIN_ACCESS_KEY"; AS="$S3_ADMIN_SECRET_KEY"
PA="$S3_PUBLIC_ACCESS_KEY"; PS="$S3_PUBLIC_SECRET_KEY"
VA="$S3_PRIVATE_ACCESS_KEY"; VS="$S3_PRIVATE_SECRET_KEY"

# 원본은 관리 신원으로 조건부 생성하고, 같은 키에 다른 바이트를 보낸다.
b="$S3_PUBLIC_RAW_BUCKET"
expect_ok "관리 신원의 원본 조건부 생성" "$AA" "$AS" s3api put-object --bucket "$b" --key "$key" --body "$scratch/original" --if-none-match '*'
expect_error 'PreconditionFailed|412' "관리 신원의 원본 조건부 재쓰기(412)" "$AA" "$AS" \
  s3api put-object --bucket "$b" --key "$key" --body "$scratch/replacement" --if-none-match '*'
expect_denied "공개 영역 신원의 원본 무조건 덮어쓰기(403)" "$PA" "$PS" \
  s3api put-object --bucket "$b" --key "$key" --body "$scratch/replacement"
expect_denied "공개 영역 신원의 새 원본 조건부 생성(403)" "$PA" "$PS" \
  s3api put-object --bucket "$b" --key "$key-x" --body "$scratch/original" --if-none-match '*'
expect_denied "공개 영역 신원의 원본 삭제(403)" "$PA" "$PS" s3api delete-object --bucket "$b" --key "$key"
if as "$PA" "$PS" s3api get-object --bucket "$b" --key "$key" "$scratch/readback" >/dev/null 2>&1 &&
   readback_sha="$(sha256sum < "$scratch/readback")" && [ "$original_sha" = "$readback_sha" ]; then
  echo "ok   공개 영역 신원이 읽은 원본 바이트가 그대로다"
else
  echo "FAIL 공개 영역 신원이 원본을 읽지 못했거나 원본 바이트가 바뀌었다"; fail=1
fi

b="$S3_PUBLIC_DERIVED_BUCKET"
expect_ok "공개 영역 신원이 $b 에 쓴다" "$PA" "$PS" s3api put-object --bucket "$b" --key "$key" --body "$scratch/original"
expect_ok "공개 영역 신원이 $b 를 읽는다" "$PA" "$PS" s3api get-object --bucket "$b" --key "$key" /dev/null
for b in "$S3_PUBLIC_RAW_BUCKET" "$S3_PUBLIC_DERIVED_BUCKET"; do
  expect_denied "개인 영역 신원이 $b 에 쓴다"   "$VA" "$VS" s3api put-object --bucket "$b" --key "$key-x" --body "$scratch/original"
  expect_denied "개인 영역 신원이 $b 를 읽는다" "$VA" "$VS" s3api get-object --bucket "$b" --key "$key" /dev/null
done
b="$S3_PRIVATE_BUCKET"
expect_ok     "개인 영역 신원이 $b 에 쓴다"   "$VA" "$VS" s3api put-object --bucket "$b" --key "$key" --body "$scratch/original"
expect_ok     "개인 영역 신원이 $b 를 읽는다" "$VA" "$VS" s3api get-object --bucket "$b" --key "$key" /dev/null
expect_denied "공개 영역 신원이 $b 에 쓴다"   "$PA" "$PS" s3api put-object --bucket "$b" --key "$key-x" --body "$scratch/original"
expect_denied "공개 영역 신원이 $b 를 읽는다" "$PA" "$PS" s3api get-object --bucket "$b" --key "$key" /dev/null

# 버킷 목록은 신원이 접근할 수 있는 버킷만 돌려준다(거부가 아니라 필터링).
visible() { as "$1" "$2" s3api list-buckets --query 'Buckets[].Name' --output text 2>/dev/null | tr '\t' '\n' | sort | tr '\n' ' '; }
want_public="$(printf '%s\n%s\n' "$S3_PUBLIC_RAW_BUCKET" "$S3_PUBLIC_DERIVED_BUCKET" | sort | tr '\n' ' ')"
if [ "$(visible "$PA" "$PS")" = "$want_public" ]; then echo "ok   공개 영역 신원에게는 공개 버킷만 보인다"; else echo "FAIL 공개 영역 신원에게 보이는 버킷이 다르다"; fail=1; fi
if [ "$(visible "$VA" "$VS")" = "$S3_PRIVATE_BUCKET " ]; then echo "ok   개인 영역 신원에게는 개인 버킷만 보인다"; else echo "FAIL 개인 영역 신원에게 보이는 버킷이 다르다"; fail=1; fi
expect_denied "공개 영역 신원이 버킷을 만든다" "$PA" "$PS" s3api create-bucket --bucket "zz-denied-$$"
expect_denied "개인 영역 신원이 버킷을 만든다" "$VA" "$VS" s3api create-bucket --bucket "zz-denied-$$"

# 정리: 관리 신원으로 임시 객체를 지운다.
for b in "$S3_PUBLIC_RAW_BUCKET" "$S3_PUBLIC_DERIVED_BUCKET" "$S3_PRIVATE_BUCKET"; do
  as "$AA" "$AS" s3api delete-object --bucket "$b" --key "$key" >/dev/null 2>&1 || true
  as "$AA" "$AS" s3api delete-object --bucket "$b" --key "$key-x" >/dev/null 2>&1 || true
done
exit "$fail"
