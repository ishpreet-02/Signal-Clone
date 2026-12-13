import type { ReactNode } from "react";
import { ChatStoreProvider } from "./chat-store-provider";
import ChatsShell from "./chats-shell";
import MessageRealtimeProvider from "./message-realtime-provider";

export default function ChatsLayout({ children }: { children: ReactNode }) {
  return (
    <MessageRealtimeProvider>
      <ChatStoreProvider>
        <ChatsShell>{children}</ChatsShell>
      </ChatStoreProvider>
    </MessageRealtimeProvider>
  );
}
