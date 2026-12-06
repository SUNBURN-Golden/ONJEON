# Decision: vocab 1.6.0 changed wire values (`error_class` `"V"`→`"validation"`, 11 fields string→enum) while th

Decided by Claude Sonnet 5.5 xhigh (ONJEON autoloop, 2026-12-06 20:01 KST); reversible.

**Decision:** 현재 계약을 0.2.0으로 올리고 검증된 main 커밋에 첫 태그 contracts-0.2.0을 게시한다. 같은 변경에서 생성 패키지, contracts_version, Cargo 잠금 파일을 동기화한다. 태그 게시 후 바로 다음 후속 커밋에서 CI 호환성 단계에 ONJ_REQUIRE_BASELINE=1을 설정한다.

**Why:** 저장소의 compat.py로 57f14e70과 어휘 1.6.0 병합 커밋 5e06eb54를 비교해 비호환 변경 13건을 확인했다. 이 중 11건이 문자열에서 enum으로 바뀐 필드이며, ErrorResponse 픽스처의 error_class도 V에서 validation으로 바뀌었다. 버전 규칙은 이 변경에 0.1.0과 0.1.1을 거부하고 0.2.0을 허용했다. 버전 규칙 시험과 호환성 증거 로그 시험도 통과했다. check_compat.sh --latest는 HEAD 자체의 태그를 제외하므로 엄격 모드는 태그의 후속 커밋에서 켜야 한다. 태그 게시와 CI 적용은 대기 중이며, 후속 CI가 contracts-0.2.0을 선택해 Rust·TypeScript·Dart 검사를 통과한 로그를 finding의 완료 증거로 삼는다.

**Options:** ['contracts-0.1.0을 변경 직전 커밋 57f14e70에 소급 부여한다. 이 커밋은 회귀 비교에 쓸 수 있지만, 태그만 추가하면 현재 계약의 버전 위반은 남는다.', 'contracts-0.2.0을 첫 태그로 게시하고 57f14e70은 과거 변경의 비교 기준으로 사용한다. 이 방안을 채택한다.']

**Revisit if:** 이미 배포된 0.1.0 계약 산출물이나 기존 원격 contracts-* 태그가 확인되면, 해당 커밋을 기준으로 이전 소비자의 호환성과 마이그레이션 범위를 다시 판단한다.
