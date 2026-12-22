import { useId, useState } from "react";

import { SEVERITY_WORDS } from "../lib/words.js";

export function SeverityEditor({ severities, value, onChange }) {
  const name = useId();
  return (
    <fieldset className="editor severity-editor">
      <legend>How urgent should it be?</legend>
      {severities.map((severity) => (
        <label key={severity.value} data-severity={severity.value}>
          <input
            type="radio"
            name={name}
            value={severity.value}
            checked={value === severity.value}
            onChange={() => onChange(severity.value)}
          />
          <span>
            <strong>{SEVERITY_WORDS[severity.value] ?? severity.value}</strong>
            <small>{severity.description}</small>
          </span>
        </label>
      ))}
    </fieldset>
  );
}

export function TeamEditor({ teams, value, onChange }) {
  const id = useId();
  const chosen = teams.find((team) => team.id === value);
  return (
    <div className="editor">
      <label htmlFor={id}>Which team should take it?</label>
      <select id={id} value={value ?? ""} onChange={(event) => onChange(event.target.value)}>
        {value === null && (
          <option value="" disabled>
            Pick a team
          </option>
        )}
        {value !== null && !chosen && <option value={value}>{value}</option>}
        {teams.map((team) => (
          <option key={team.id} value={team.id}>
            {team.name}
          </option>
        ))}
      </select>
      {chosen && <p className="field-help">{chosen.description}</p>}
    </div>
  );
}

export function ComponentsEditor({ value, onChange }) {
  const id = useId();
  const [name, setName] = useState("");

  function add() {
    const clean = name.trim();
    if (clean && !value.includes(clean)) onChange([...value, clean]);
    setName("");
  }

  return (
    <div className="editor">
      <label htmlFor={id}>Parts of the product involved</label>
      <ul className="tags">
        {value.map((component) => (
          <li key={component}>
            <button
              type="button"
              className="tag removable"
              aria-label={`Remove ${component}`}
              onClick={() => {
                onChange(value.filter((other) => other !== component));
                document.getElementById(id).focus();
              }}
            >
              {component}
              <svg viewBox="0 0 12 12" width="12" height="12" aria-hidden="true">
                <path d="M2 2l8 8M10 2l-8 8" />
              </svg>
            </button>
          </li>
        ))}
      </ul>
      <div className="add-row">
        <input
          id={id}
          type="text"
          value={name}
          placeholder="Add another"
          onChange={(event) => setName(event.target.value)}
          onKeyDown={(event) => {
            if (event.key !== "Enter") return;
            event.preventDefault();
            add();
          }}
        />
        <button type="button" className="button" onClick={add}>
          Add
        </button>
      </div>
    </div>
  );
}
