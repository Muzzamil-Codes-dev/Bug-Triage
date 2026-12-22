import { Link } from "../router.jsx";
import Ladybird from "./Ladybird.jsx";
import ThemeToggle from "./ThemeToggle.jsx";

export default function SiteHeader({ routeName }) {
  return (
    <header className="site-header">
      <Link to="/" className="brand" aria-label="Bug Triage, home">
        <Ladybird />
        <span>Bug Triage</span>
      </Link>
      <nav aria-label="Main">
        <Link to="/inbox" aria-current={routeName === "inbox" ? "page" : undefined}>
          Inbox
        </Link>
        {routeName !== "home" && (
          <Link to="/" className="nav-new">
            New<span className="wide-only">&nbsp;report</span>
          </Link>
        )}
        <ThemeToggle />
      </nav>
    </header>
  );
}
