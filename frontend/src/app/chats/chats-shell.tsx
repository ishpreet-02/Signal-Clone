"use client";

import { usePathname } from "next/navigation";
import { Suspense, useEffect, useState, type ReactNode } from "react";
import { useAuth } from "@/auth/auth-provider";
import ChatFrame from "./chat-frame";

const developmentFixturePaths = new Set([
  "/chats/development-preview",
  "/chats/development-direct-preview",
]);

function PathnameSync({ onPathname }: { onPathname: (pathname: string) => void }) {
  const pathname = usePathname();
  useEffect(() => {
    onPathname(pathname);
  }, [onPathname, pathname]);
  return null;
}

export default function ChatsShell({ children }: { children: ReactNode }) {
  const [pathname, setPathname] = useState("/chats");
  const { status, user } = useAuth();
  const isFixture =
    process.env.NODE_ENV === "development" && developmentFixturePaths.has(pathname);

  const authenticatedShell =
    !isFixture && status === "authenticated" && Boolean(user) && Boolean(user?.profile_complete);
  const activeConversation = /^\/chats\/.+/.test(pathname);

  return (
    <>
      <Suspense fallback={null}>
        <PathnameSync onPathname={setPathname} />
      </Suspense>
      {authenticatedShell ? (
        <ChatFrame activeConversation={activeConversation}>{children}</ChatFrame>
      ) : (
        children
      )}
    </>
  );
}
