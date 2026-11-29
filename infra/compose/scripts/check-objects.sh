#!/bin/sh
# 자기 영역의 앱 키로만 실행한다. 입력은 이 영역의 버킷 이름들이다.
set -eu
[ "$#" -gt 0 ] || exit 1
export AWS_MAX_ATTEMPTS=2
s3api() { aws --cli-connect-timeout 5 --cli-read-timeout 30 s3api "$@"; }

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
key="smoke/$(basename "$tmp")"
for bucket do
  printf 'synthetic smoke object for %s at %s\n' "$bucket" "$key" >"$tmp/sent"
  s3api put-object --bucket "$bucket" --key "$key" --body "$tmp/sent" >/dev/null
  s3api get-object --bucket "$bucket" --key "$key" "$tmp/received" >/dev/null
  expected="$(sha256sum <"$tmp/sent")"
  actual="$(sha256sum <"$tmp/received")"
  [ "$actual" = "$expected" ] || { echo "FAIL $bucket object content mismatch" >&2; exit 1; }
  echo "ok   $bucket put/get (bytes match)"
  s3api delete-object --bucket "$bucket" --key "$key" >/dev/null
done

visible="$(s3api list-buckets --query 'Buckets[].Name' --output text)"
[ "$(printf '%s\n' "$visible" | tr '\t' '\n' | sort)" = "$(printf '%s\n' "$@" | sort)" ]
echo "ok   $AWS_ENDPOINT_URL lists only $*"

if out="$(s3api create-bucket --bucket "zz-denied-$(basename "$tmp" | tr '[:upper:].' '[:lower:]-')" 2>&1)"; then
  echo "FAIL 앱 역할이 버킷을 만들었다" >&2; exit 1
elif printf '%s' "$out" | grep -qE 'AccessDenied|Forbidden|\(403\)'; then
  echo "ok   $AWS_ENDPOINT_URL denies bucket creation by the app identity"
else
  echo "FAIL 접근 거부가 아닌 오류" >&2; exit 1
fi
