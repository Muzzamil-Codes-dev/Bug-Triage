import Ladybird from "./Ladybird.jsx";

/** A full-page state: empty, missing or broken. */
export default function Message({ title, headingRef, children, actions }) {
  return (
    <section className="message">
      <Ladybird />
      <h1 ref={headingRef} tabIndex={-1}>
        {title}
      </h1>
      <p>{children}</p>
      <div className="button-row">{actions}</div>
    </section>
  );
}
