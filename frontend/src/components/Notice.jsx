/** A message beside the thing it is about. Errors interrupt, the rest wait. */
export default function Notice({ tone = "info", title, children }) {
  return (
    <div className="notice" data-tone={tone} role={tone === "error" ? "alert" : "status"}>
      <strong>{title}</strong>
      <div>{children}</div>
    </div>
  );
}
