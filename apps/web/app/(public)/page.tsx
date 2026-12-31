function PolicyIllustration() {
  return (
    <svg className="art" viewBox="0 0 480 400" aria-hidden="true">
      <path fill="#e8d9cd" d="M33 241C56 110 171 26 320 36c110 8 178 160 102 266-55 76-187 93-280 59S20 311 33 241Z" />
      <g stroke="#513c30" strokeWidth="3.5" strokeLinejoin="round" strokeLinecap="round">
        <rect x="116" y="72" width="218" height="270" fill="#ba795e" rx="11" transform="rotate(-13 225 207)" />
        <rect x="137" y="65" width="218" height="270" fill="#fffaf1" rx="11" transform="rotate(4 246 200)" />
        <g transform="rotate(4 246 200)">
          <path fill="#e8d9cd" d="M287 64h39v60l-20-17-19 17Z" />
          <path d="M168 112h86M168 134h56" strokeWidth="7" />
          <path d="M168 174h155M168 198h128M168 222h151M168 246h111M168 270h133" />
          <path stroke="#ae583f" strokeWidth="9" d="M169 296h74" />
        </g>
        <g transform="translate(290 220)">
          <path d="m53 37 84 80-20 20-81-85" fill="#9a371d" />
          <circle r="80" fill="#f6f4ee" />
          <circle r="68" fill="#f3e2d5" />
          <path stroke="#9a371d" strokeWidth="11" fill="none" d="m-32-1 21 22 43-46" />
        </g>
        <path d="M73 56v44M51 78h44M399 92v29M385 106h28" stroke="#9a371d" />
      </g>
    </svg>
  );
}

export default function Home() {
  return (
    <>
      <section className="hero">
        <div>
          <p className="kicker">보험을 읽는 기준</p>
          <h1>보장받는 조건,<br />놓치기 쉬운 예외</h1>
          <p className="lead">같은 사고라도 약관에 따라 결과가 달라집니다. 사례로 조건을 바꿔 보고 판단의 근거가 된 조항을 직접 확인하세요.</p>
          <a className="button" href="/how-it-works">사례로 살펴보기 <span aria-hidden="true">→</span></a>
        </div>
        <PolicyIllustration />
      </section>
      <section className="guide">
        <h2>자료를 믿기 전에</h2>
        <a href="/coverage">어디까지 확인했나요?</a>
        <a href="/coverage/releases">무엇이 바뀌었나요?</a>
        <a href="/principles">어떤 원칙을 지키나요?</a>
      </section>
    </>
  );
}
