export default function PublicLayout({ children }: { children: React.ReactNode }) {
  return (
    <>
      <a className="skip" href="#main">본문 바로가기</a>
      <header>
        <div className="shell bar">
          <a className="brand" href="/" aria-label="온전 홈">
            <svg viewBox="0 0 40 40" aria-hidden="true">
              <circle cx="20" cy="20" r="16" fill="none" stroke="currentColor" strokeWidth="4" />
              <path d="M6 29 16 16l7 7 12-15" stroke="currentColor" fill="none" strokeWidth="4" />
            </svg>
            온전
          </a>
          <nav aria-label="주요 메뉴">
            <a href="/how-it-works">이용 방법</a>
            <a href="/principles">원칙</a>
            <a href="/coverage">자료 범위</a>
            <a href="/support">도움말</a>
          </nav>
        </div>
      </header>
      <main id="main" tabIndex={-1} className="shell">{children}</main>
      <footer>
        <div className="shell">
          <p>온전 · 시험 환경입니다. 실제 계약이나 견적에 적용할 수 없습니다.</p>
          <nav aria-label="운영 정보">
            <a href="/coverage/releases">변경과 정정</a>
            <a href="/status">서비스 상태</a>
            <a href="/legal/terms">이용약관</a>
            <a href="/legal/privacy">개인정보 처리방침</a>
          </nav>
        </div>
      </footer>
    </>
  );
}
