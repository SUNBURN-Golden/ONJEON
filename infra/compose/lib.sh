#!/usr/bin/env bash
# up.sh, down.sh, smoke.sh가 공유하는 함수. 직접 실행하지 않는다.
# 상태 파일 위치는 ONJEON_COMPOSE_STATE_DIR(기본: 이 디렉터리)로 바꿀 수 있다. smoke.sh가 격리 실행에 쓴다.

COMPOSE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
STATE_DIR="${ONJEON_COMPOSE_STATE_DIR:-$COMPOSE_DIR}"
ENV_FILE="$STATE_DIR/.env"
GENERATED_DIR="$STATE_DIR/.generated"

# 비밀값이어야 하는 키: 비어 있으면 무작위 값으로 채운다. 접미사로 판별한다.
SECRET_KEY_RE='^[A-Z0-9_]+(_PASSWORD|_SECRET_KEY|_ACCESS_KEY)$'

die() { echo "error: $*" >&2; exit 1; }

# 무작위 16진 문자열 N바이트. 외부 도구에 의존하지 않도록 /dev/urandom을 쓴다.
rand_hex() {
  od -An -N"$1" -tx1 /dev/urandom | tr -d ' \n'
}

# .env가 없으면 .env.example을 복사하고, 빠진 키를 덧붙이고, 비어 있는 비밀값만 채운다. 이미 채워진 값은 바꾸지 않는다.
ensure_env() {
  mkdir -p "$STATE_DIR"
  [ -f "$ENV_FILE" ] || { (umask 077; cp "$COMPOSE_DIR/.env.example" "$ENV_FILE"); }
  chmod 600 "$ENV_FILE"
  local tmp line key val
  tmp="$(mktemp "$STATE_DIR/.env.XXXXXX")"
  chmod 600 "$tmp"
  # 기존 줄을 보존하고 빠진 키만 보충한다. 갱신 시 개인 S3 포트는 Docker가 배정한다.
  awk -F= '
    FILENAME == ARGV[1] { present[$1] = 1; print; next }
    /^[A-Z0-9_]+=/ && !($1 in present) {
      if ($1 == "S3_PRIVATE_API_PORT") print $1 "="
      else print
    }
  ' "$ENV_FILE" "$COMPOSE_DIR/.env.example" | while IFS= read -r line; do
    key="${line%%=*}"
    if [[ "$line" == *=* && "$key" =~ $SECRET_KEY_RE ]]; then
      val="${line#*=}"
      if [ -z "$val" ]; then
        case "$key" in
          *_ACCESS_KEY) val="$(rand_hex 10)" ;;
          *) val="$(rand_hex 24)" ;;
        esac
        line="$key=$val"
      fi
    fi
    printf '%s\n' "$line"
  done >"$tmp"
  mv "$tmp" "$ENV_FILE"
}

# .env에서 키 하나를 읽는다. 값을 셸로 평가하지 않는다.
env_get() {
  local line
  line="$(grep -E "^$1=" "$ENV_FILE" | tail -n 1)" || true
  printf '%s' "${line#*=}"
}

check_ident() {
  [[ "$2" =~ ^[A-Za-z0-9_-]+$ ]] || die "$1 must match [A-Za-z0-9_-]+ (got an unusable value)"
}

# 각 인스턴스에는 자기 영역의 관리 계정과 앱 계정만 등록한다.
write_zone_config() {
  local zone="$1" prefix="$2" action tmp separator=""
  shift 2
  tmp="$(mktemp "$GENERATED_DIR/s3-$zone.XXXXXX")"
  {
    printf '{\n  "identities": [\n'
    printf '    {"name":"%s-admin","credentials":[{"accessKey":"%s","secretKey":"%s"}],"actions":["Admin","Read","Write","List","Tagging"]},\n' \
      "$zone" "$(env_get "${prefix}_ADMIN_ACCESS_KEY")" "$(env_get "${prefix}_ADMIN_SECRET_KEY")"
    printf '    {"name":"%s-zone","credentials":[{"accessKey":"%s","secretKey":"%s"}],"actions":[' \
      "$zone" "$(env_get "${prefix}_ACCESS_KEY")" "$(env_get "${prefix}_SECRET_KEY")"
    for action in "$@"; do
      printf '%s"%s"' "$separator" "$action"
      separator=","
    done
    printf ']}\n  ]\n}\n'
  } >"$tmp"
  chmod 644 "$tmp"
  mv "$tmp" "$GENERATED_DIR/s3-$zone.json"
}

render_s3_config() {
  local name value credentials=() suffix prefix
  for prefix in S3_PUBLIC_ADMIN S3_PUBLIC S3_PRIVATE_ADMIN S3_PRIVATE; do
    for suffix in ACCESS_KEY SECRET_KEY; do
      name="${prefix}_${suffix}"
      value="$(env_get "$name")"
      check_ident "$name" "$value"
      credentials+=("$value")
    done
  done
  if [[ -n "$(printf '%s\n' "${credentials[@]}" | sort | uniq -d)" ]]; then
    die "object store credentials must be distinct"
  fi
  local raw derived private
  raw="$(env_get S3_PUBLIC_RAW_BUCKET)"; derived="$(env_get S3_PUBLIC_DERIVED_BUCKET)"; private="$(env_get S3_PRIVATE_BUCKET)"
  check_ident S3_PUBLIC_RAW_BUCKET "$raw"
  check_ident S3_PUBLIC_DERIVED_BUCKET "$derived"
  check_ident S3_PRIVATE_BUCKET "$private"
  if [[ "$raw" == "$derived" || "$raw" == "$private" || "$derived" == "$private" ]]; then
    die "bucket names must be three different names"
  fi
  mkdir -p "$GENERATED_DIR"
  chmod 700 "$GENERATED_DIR"
  write_zone_config public S3_PUBLIC "Read:$raw" "List:$raw" "Read:$derived" "Write:$derived" "List:$derived"
  write_zone_config private S3_PRIVATE "Read:$private" "Write:$private" "List:$private"
}

compose_project() {
  local project
  project="$(env_get COMPOSE_PROJECT_NAME)"
  printf '%s' "${project:-onjeon-local}"
}

# docker compose 호출. 프로젝트 디렉터리와 환경 파일을 고정한다.
dc() {
  # -p를 명시한다: 격리 실행(smoke.sh)이 개발용 스택과 같은 프로젝트 이름으로 섞이지 않게 한다.
  ONJEON_S3_CONFIG_DIR="$GENERATED_DIR" docker compose --project-directory "$COMPOSE_DIR" \
    -p "$(compose_project)" --env-file "$ENV_FILE" -f "$COMPOSE_DIR/docker-compose.yml" "$@"
}

need_docker() {
  command -v docker >/dev/null 2>&1 || die "docker not found"
  docker compose version >/dev/null 2>&1 || die "docker compose v2 plugin not found"
}
