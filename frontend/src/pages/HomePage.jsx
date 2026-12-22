import { useRef } from "react";

import ExampleExplorer from "../components/ExampleExplorer.jsx";
import ReportBox from "../components/ReportBox.jsx";
import { useViewFocus } from "../router.jsx";

export default function HomePage({ options }) {
  const headingRef = useViewFocus("home");
  const inputRef = useRef(null);

  return (
    <>
      <section className="hero">
        <div className="hero-words">
          <h1 ref={headingRef} tabIndex={-1}>
            <span>Messy bug report in.</span> <span>Clear next step out.</span>
          </h1>
          <p className="lead">
            Paste what someone sent you. Get back what is wrong, how urgent it is
            and who should take it, with the exact words behind each answer.
          </p>
        </div>
        <ReportBox options={options} inputRef={inputRef} />
      </section>

      <section className="how" aria-labelledby="how-title">
        <div className="section-intro">
          <h2 id="how-title">See where every answer comes from</h2>
          <p>
            Pick an answer and the words it rests on light up in the report. This
            example was written by hand to show the idea.
          </p>
        </div>
        <ExampleExplorer />
      </section>

      <section className="last-word" aria-labelledby="last-word-title">
        <h2 id="last-word-title">You always have the last word</h2>
        <ul>
          <li>
            <h3>Approve it</h3>
            <p>Fix the urgency, the team or the parts involved first, right on the page.</p>
          </li>
          <li>
            <h3>Send it back</h3>
            <p>Say what was missed. The report is read again with your note in mind.</p>
          </li>
          <li>
            <h3>Turn it down</h3>
            <p>Not a bug, or not worth chasing? Reject it and move on.</p>
          </li>
        </ul>
        <button
          type="button"
          className="button primary big"
          onClick={() => inputRef.current.focus()}
        >
          Try it with a report
        </button>
      </section>
    </>
  );
}
