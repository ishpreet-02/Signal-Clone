import { Suspense } from "react";
import ConversationRoute from "../conversation-route";

function ConversationLoading() {
  return <main role="status" style={{ minHeight: "100dvh", display: "grid", placeItems: "center", color: "#535963" }}>Loading…</main>;
}

export default function ConversationPage() {
  return (
    <Suspense fallback={<ConversationLoading />}>
      <ConversationRoute />
    </Suspense>
  );
}
