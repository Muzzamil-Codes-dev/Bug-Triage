import Message from "../components/Message.jsx";
import { Link, useViewFocus } from "../router.jsx";

export default function NotFoundPage() {
  const headingRef = useViewFocus("not-found");
  return (
    <Message
      title="This page wandered off"
      headingRef={headingRef}
      actions={
        <>
          <Link to="/" className="button primary">
            Start a new report
          </Link>
          <Link to="/inbox" className="button">
            Open the inbox
          </Link>
        </>
      }
    >
      The address may be mistyped. Nothing is broken on your side.
    </Message>
  );
}
