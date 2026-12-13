import { Suspense } from "react";
import ConversationRoute from "../conversation-route";

function ConversationLoading() {
  return <div className="conversation-workspace-loading" role="status">Loading conversation…</div>;
}

export default function ConversationPage() {
  return (
    <Suspense fallback={<ConversationLoading />}>
      <ConversationRoute />
    </Suspense>
  );
}
