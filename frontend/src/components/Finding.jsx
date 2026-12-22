import { useId } from "react";

const INTERACTIVE = "button, a, input, select, label, fieldset, .quotes";

/**
 * One part of the answer. Picking it lights up its evidence in the report and
 * shows the quotes in place, which is what makes it work on a phone.
 */
export default function Finding({
  as: Tag = "section",
  name,
  title,
  evidence,
  selection,
  onSelect,
  onFindInReport,
  action,
  editor,
  children,
}) {
  const quotesId = useId();
  const isOpen = selection.name === name;
  const canOpen = evidence.length > 0;

  function toggle() {
    onSelect(
      isOpen ? { name: null, ids: [] } : { name, ids: evidence.map((e) => e.id) },
    );
  }

  // A bigger target for pointers. The button below does the same by keyboard.
  function handleClick(event) {
    const isSelectingText = window.getSelection()?.toString();
    if (!canOpen || isSelectingText || event.target.closest(INTERACTIVE)) return;
    toggle();
  }

  return (
    <Tag
      className="finding"
      data-open={isOpen || undefined}
      data-clickable={canOpen || undefined}
      onClick={handleClick}
    >
      {title && <h2>{title}</h2>}
      {children}
      <div className="finding-actions">
        {canOpen && (
          <button
            type="button"
            className="evidence-toggle"
            aria-expanded={isOpen}
            aria-controls={quotesId}
            onClick={toggle}
          >
            {isOpen ? "Hide the words behind this" : "Show the words behind this"}
          </button>
        )}
        {action}
      </div>
      <ul id={quotesId} className="quotes" hidden={!isOpen}>
        {evidence.map((item) => (
          <li key={item.id}>
            <blockquote>{item.quote}</blockquote>
            <button
              type="button"
              className="text-button"
              onClick={() => {
                onSelect({ name, ids: [item.id] });
                onFindInReport();
              }}
            >
              Find it in the report
            </button>
          </li>
        ))}
      </ul>
      {editor}
    </Tag>
  );
}
