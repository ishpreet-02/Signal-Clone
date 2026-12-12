import Image from "next/image";
import Link from "next/link";

function Navigation() {
  return (
    <header className="site-header">
      <nav className="nav-inner" aria-label="Main navigation">
        <a className="wordmark" href="#top">
          <svg className="wordmark-symbol" viewBox="0 0 56 56" aria-hidden="true">
            <path d="M28 3a25 25 0 0 0-22 37L4 52l12-3A25 25 0 1 0 28 3Z" fill="none" stroke="currentColor" strokeWidth="2.5" strokeDasharray="5 2" strokeLinejoin="round" />
            <path d="M28 8a20 20 0 0 0-17.5 30L9 47l9-2.5A20 20 0 1 0 28 8Z" fill="currentColor" />
          </svg>
          Signal
        </a>
        <div className="nav-links">
          <a href="#features">Explore</a>
          <a href="#about">About</a>
          <Link className="nav-cta" href="/login">Get Started</Link>
        </div>
      </nav>
    </header>
  );
}

function Announcement() {
  return (
    <aside className="announcement" aria-label="About this project">
      <div className="announcement-inner">
        <svg className="announcement-art" viewBox="0 0 160 105" aria-hidden="true">
          <path d="M0 87 29 66l23 17 29-27 29 25 25-16 25 19v21H0Z" fill="#d7eaf4" />
          <path d="M0 96q33-13 70-1t90-5v15H0Z" fill="#c1dfed" />
          <path d="M42 104V72m0 17C30 88 25 82 24 74c11 0 17 5 18 15Zm0 4c2-12 10-17 22-17-1 10-9 16-22 17Z" fill="#9bc998" stroke="#213a4a" strokeWidth="2" />
          <g transform="rotate(-10 86 35)" stroke="#213a4a" strokeWidth="2" strokeLinejoin="round">
            <path d="M68 29 55 17l-5 8 19 14" fill="#8fb1ef" />
            <path d="M100 23q16-1 16 12t-14 15" fill="none" />
            <path d="M99 27q10 0 10 8t-8 11" fill="none" />
            <path d="M70 19h30l2 38H70Z" fill="#8fb1ef" />
            <path d="M85 31c-4-5-10 0-5 6l5 6 5-6c5-6-1-11-5-6Z" fill="#3155a6" />
          </g>
        </svg>
        <p>As an independent nonprofit, Signal needs your donations to keep thriving. <a href="https://signal.org/donate/">Give Today!</a></p>
      </div>
    </aside>
  );
}

function Hero() {
  return (
    <>
      <Announcement />
      <section className="hero" aria-labelledby="hero-title">
        <div className="hero-inner">
          <div className="hero-copy">
            <h1 id="hero-title">Speak Freely</h1>
            <p>About the official Signal app: Say &quot;hello&quot; to a nonprofit messaging and calling experience focused on your privacy, combined with all the features you expect.</p>
            <Link className="hero-button" href="/login">Get Started</Link>
          </div>
          <div className="hero-art">
            <Image src="/illustrations/phone-preview.png" alt="Illustrative previews of a video call and a dark conversation on two overlapping phones" width={1212} height={1298} priority />
          </div>
        </div>
      </section>
    </>
  );
}

function Features() {
  return (
    <section id="features" className="features">
      <div className="section-intro">
        <h2>Why Signal Clone?</h2>
        <p>A familiar place to connect, built as a learning project.</p>
      </div>
      <div className="feature-row">
        <div className="feature-copy">
          <h3>Share a moment</h3>
          <p>Direct and group conversations are planned, bringing everyday chats together in one place.</p>
          <span>Messaging is coming soon.</span>
        </div>
        <div className="feature-preview" aria-hidden="true">
          <div className="preview-window">
            <div className="preview-heading"><span className="preview-avatar">M</span> Maya <span>•••</span></div>
            <div className="preview-message">How has your day been?</div>
            <div className="preview-message preview-reply">Good! Let&apos;s catch up soon.</div>
            <div className="preview-message">Sounds great!</div>
          </div>
        </div>
      </div>
    </section>
  );
}

function About() {
  return (
    <section id="about" className="about-section">
      <div className="about-inner">
        <h2>Built to learn, made to connect.</h2>
        <div>
          <p>Signal Clone is an independent educational project inspired by Signal. It is not affiliated with or endorsed by Signal.</p>
          <p>End-to-end encryption is not implemented. Calls, stories and linked devices are coming soon placeholders.</p>
          <a href="https://signal.org/">Visit the official Signal website</a>
        </div>
      </div>
    </section>
  );
}

function Footer() {
  return (
    <footer className="site-footer">
      <div className="footer-inner">
        <div><a className="footer-brand" href="#top">Signal Clone</a><p>Independent educational project.<br />Not affiliated with Signal.</p></div>
        <div className="footer-links"><a href="#features">Explore</a><a href="#about">About</a><Link href="/login">Get Started</Link></div>
        <div className="footer-links"><a href="https://signal.org/">Official Signal website</a><a href="https://signal.org/brand/">Brand guidelines</a></div>
      </div>
    </footer>
  );
}

export default function Home() {
  return (
    <div id="top">
      <a className="skip-link" href="#main">Skip to content</a>
      <Navigation />
      <main id="main"><Hero /><Features /><About /></main>
      <Footer />
    </div>
  );
}
