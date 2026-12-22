import { useEffect } from "react";

import SiteFooter from "./components/SiteFooter.jsx";
import SiteHeader from "./components/SiteHeader.jsx";
import { useOptions } from "./hooks/useOptions.js";
import { ANNOUNCER_ID } from "./lib/announce.js";
import HomePage from "./pages/HomePage.jsx";
import InboxPage from "./pages/InboxPage.jsx";
import NotFoundPage from "./pages/NotFoundPage.jsx";
import TriagePage from "./pages/TriagePage.jsx";
import { matchRoute, useUrl } from "./router.jsx";

const PAGE_TITLES = {
  home: "Bug Triage",
  inbox: "Inbox | Bug Triage",
  triage: "Triage | Bug Triage",
  "not-found": "Page not found | Bug Triage",
};

function skipToContent(event) {
  event.preventDefault();
  document.getElementById("main").focus();
}

export default function App() {
  const url = useUrl();
  const route = matchRoute(url.pathname);
  const options = useOptions();

  useEffect(() => {
    document.title = PAGE_TITLES[route.name];
  }, [route.name]);

  return (
    <>
      <a className="skip-link" href="#main" onClick={skipToContent}>
        Skip to content
      </a>
      <div className="backdrop" data-page={route.name} aria-hidden="true">
        <i /> <i /> <i />
      </div>
      <SiteHeader routeName={route.name} />
      {options.options?.demo && (
        <aside className="demo-note" aria-label="Demo mode">
          <strong>Demo mode.</strong> Answers come from a small offline stand-in,
          not a real language model, so do not judge the quality by them.
        </aside>
      )}
      <main id="main" tabIndex={-1}>
        {route.name === "home" && <HomePage options={options.options} />}
        {route.name === "inbox" && (
          <InboxPage status={url.searchParams.get("status") ?? ""} />
        )}
        {route.name === "triage" && (
          <TriagePage key={route.id} id={route.id} options={options} />
        )}
        {route.name === "not-found" && <NotFoundPage />}
      </main>
      <SiteFooter />
      <div id={ANNOUNCER_ID} className="visually-hidden" role="status" />
    </>
  );
}
