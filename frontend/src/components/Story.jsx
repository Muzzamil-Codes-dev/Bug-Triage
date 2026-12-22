import { useMemo, useState } from "react";

import { groupEvidence } from "../lib/findings.js";
import { SEVERITY_WORDS, formatTime } from "../lib/words.js";
import { Link } from "../router.jsx";
import { ComponentsEditor, SeverityEditor, TeamEditor } from "./FieldEditors.jsx";
import Finding from "./Finding.jsx";

function ChangeButton({ what, isOpen, onClick }) {
  return (
    <button type="button" className="text-button" aria-expanded={isOpen} onClick={onClick}>
      {isOpen ? "Done" : `Change ${what}`}
    </button>
  );
}

function Provenance({ field, changes, corrected }) {
  if (field in changes) {
    return <p className="provenance">Your change. It is saved when you approve.</p>;
  }
  if (corrected.includes(field)) {
    return <p className="provenance">Corrected by a reviewer.</p>;
  }
  return null;
}

/** The answer as something to read from top to bottom. */
export default function Story({
  triage,
  options,
  changes,
  editable,
  onEdit,
  headingRef,
  headingLevel: Heading,
  selection,
  onSelect,
  onFindInReport,
}) {
  const { result } = triage;
  const [editing, setEditing] = useState(null);
  const groups = useMemo(() => groupEvidence(result), [result]);
  const pick = { selection, onSelect, onFindInReport };

  const severity = changes.severity ?? result.severity.value;
  // The written reason explains the original urgency, not a corrected one.
  const severityWasCorrected =
    "severity" in changes || result.corrected_fields.includes("severity");
  const teamId = changes.team ?? result.team?.id ?? null;
  const team = options?.teams.find((item) => item.id === teamId) ?? result.team;
  const components = changes.components ?? result.components;
  const canEdit = editable && options !== null;
  const provenance = { changes, corrected: result.corrected_fields };
  const toggleEditor = (field) => setEditing(editing === field ? null : field);
  const hasUnknowns = result.open_questions.length > 0 || result.dropped_evidence > 0;

  return (
    <article className="story">
      <Finding name="summary" evidence={groups.summary} {...pick}>
        <p className="received">Reported {formatTime(triage.created_at)}</p>
        <Heading className="story-title" ref={headingRef} tabIndex={-1}>
          {result.title}
        </Heading>
        <p className="lead">{result.summary}</p>
      </Finding>

      <Finding
        name="urgency"
        title="How urgent is it?"
        evidence={groups.urgency}
        {...pick}
        action={
          canEdit && (
            <ChangeButton
              what="the urgency"
              isOpen={editing === "severity"}
              onClick={() => toggleEditor("severity")}
            />
          )
        }
        editor={
          canEdit &&
          editing === "severity" && (
            <SeverityEditor
              severities={options.severities}
              value={severity}
              onChange={(value) => onEdit({ severity: value })}
            />
          )
        }
      >
        <p className="verdict" data-severity={severity}>
          {SEVERITY_WORDS[severity] ?? severity}
        </p>
        {!severityWasCorrected && <p>{result.severity.reason}</p>}
        <Provenance field="severity" {...provenance} />
      </Finding>

      <Finding
        name="owner"
        title="Who should take it?"
        evidence={groups.owner}
        {...pick}
        action={
          canEdit && (
            <ChangeButton
              what="the team or parts"
              isOpen={editing === "owner"}
              onClick={() => toggleEditor("owner")}
            />
          )
        }
        editor={
          canEdit &&
          editing === "owner" && (
            <>
              <TeamEditor
                teams={options.teams}
                value={teamId}
                onChange={(value) => onEdit({ team: value })}
              />
              <ComponentsEditor
                value={components}
                onChange={(value) => onEdit({ components: value })}
              />
            </>
          )
        }
      >
        {team ? (
          <p className="verdict">{team.name}</p>
        ) : (
          <p>
            The report does not say enough to tell which team should take this.
            {canEdit && " If you know, you can pick one."}
          </p>
        )}
        <Provenance field="team" {...provenance} />
        {components.length > 0 ? (
          <>
            <p>The parts involved look like these:</p>
            <ul className="tags">
              {components.map((component) => (
                <li key={component} className="tag">
                  {component}
                </li>
              ))}
            </ul>
          </>
        ) : (
          <p>The report does not say which part of the product is involved.</p>
        )}
        <Provenance field="components" {...provenance} />
      </Finding>

      <section className="chapter">
        <h2>What probably caused it?</h2>
        {result.causes.length === 0 && (
          <p>The report does not give enough to name a likely cause.</p>
        )}
        <ul className="causes">
          {result.causes.map((cause, index) => (
            <Finding
              as="li"
              key={index}
              name={`cause-${index}`}
              evidence={groups.byCause[index]}
              {...pick}
            >
              <p>{cause.text}</p>
            </Finding>
          ))}
        </ul>
      </section>

      <section className="chapter next">
        <h2>What to do next</h2>
        {result.actions.length === 0 ? (
          <p>No next step was suggested.</p>
        ) : (
          <ol>
            {result.actions.map((action, index) => (
              <li key={index}>{action}</li>
            ))}
          </ol>
        )}
      </section>

      {hasUnknowns && (
        <section className="chapter unknown">
          <h2>What nobody knows yet</h2>
          {result.open_questions.length > 0 && (
            <ul>
              {result.open_questions.map((question, index) => (
                <li key={index}>{question}</li>
              ))}
            </ul>
          )}
          {result.dropped_evidence > 0 && (
            <p>
              {result.dropped_evidence === 1
                ? "One quote could not be found in the report, so it was left out."
                : `${result.dropped_evidence} quotes could not be found in the report, so they were left out.`}{" "}
              Read the answer with a little extra care.
            </p>
          )}
        </section>
      )}

      {result.duplicates.length > 0 && (
        <section className="chapter">
          <h2>Seen before?</h2>
          <ul className="duplicates">
            {result.duplicates.map((duplicate) => (
              <li key={duplicate.id}>
                <Link to={`/triages/${duplicate.id}`}>{duplicate.title}</Link>
                <p>{duplicate.reason}</p>
              </li>
            ))}
          </ul>
        </section>
      )}
    </article>
  );
}
