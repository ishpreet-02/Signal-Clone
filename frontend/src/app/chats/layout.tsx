import type { ReactNode } from "react";
import MessageRealtimeProvider from "./message-realtime-provider";

export default function ChatsLayout({ children }: { children: ReactNode }) {
  return <MessageRealtimeProvider>{children}</MessageRealtimeProvider>;
}
