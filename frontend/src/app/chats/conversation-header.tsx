"use client";

import Image from "next/image";
import { useState } from "react";
import type { ChatConversation } from "./conversation-types";
import ConversationMenu from "./conversation-menu";
import { ComingSoonDialog, ConversationInfoPanel } from "./conversation-dialogs";

type ConversationHeaderProps = {
  conversation: ChatConversation;
  onBack?: () => void;
  onSearch?: () => void;
  onVoiceCall?: () => void;
  onVideoCall?: () => void;
  currentUserId?: number;
  onConversationChanged?: () => void;
  onClearConversation?: () => boolean | void | Promise<boolean | void>;
  onLeaveGroup?: () => void;
};

function HeaderIcon({ name }: { name: "phone" | "video" | "search" | "more" }) {
  const paths = {
    phone: <path d="M22 16.9v3a2 2 0 0 1-2.2 2 19.8 19.8 0 0 1-8.6-3.1 19.4 19.4 0 0 1-6-6A19.8 19.8 0 0 1 2.1 4.2 2 2 0 0 1 4.1 2h3a2 2 0 0 1 2 1.7c.1 1 .4 2 .7 2.9a2 2 0 0 1-.5 2.1L8 10a16 16 0 0 0 6 6l1.3-1.3a2 2 0 0 1 2.1-.5c.9.3 1.9.6 2.9.7a2 2 0 0 1 1.7 2z" />,
    video: <><rect x="3" y="6" width="13" height="12" rx="2"/><path d="m16 10 5-3v10l-5-3"/></>,
    search: <><circle cx="11" cy="11" r="7"/><path d="m20 20-4-4"/></>,
    more: <><circle cx="12" cy="5" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="12" cy="19" r="1"/></>,
  };
  return <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">{paths[name]}</svg>;
}

export default function ConversationHeader({ conversation, onBack, onSearch, onVoiceCall, onVideoCall, currentUserId, onConversationChanged, onClearConversation, onLeaveGroup }: ConversationHeaderProps) {
  const [infoOpen, setInfoOpen] = useState(false);
  const [comingSoon, setComingSoon] = useState("");
  return (
    <>
      <header className="active-conversation-header">
        {onBack && <button type="button" className="conversation-back-button" aria-label="Back to chats" onClick={onBack}>‹</button>}
        <button type="button" className="active-conversation-identity" onClick={() => setInfoOpen(true)} aria-label={`Conversation information for ${conversation.name}`}>
          <span className="active-conversation-avatar">
            {conversation.avatarUrl ? <Image src={conversation.avatarUrl} alt="" width={42} height={42} /> : conversation.isGroup ? <Image src="/avatars/group-default.svg" alt="" width={42} height={42} /> : <span>{conversation.name.slice(0, 1).toUpperCase()}</span>}
          </span>
          <span className="active-conversation-labels">
            <strong>{conversation.name}</strong>
            {conversation.statusText && <span>{conversation.statusText}</span>}
          </span>
        </button>
        <div className="active-conversation-actions">
          <button type="button" className="active-header-button" aria-label="Voice call" title="Voice call" onClick={() => onVoiceCall ? onVoiceCall() : setComingSoon("Voice calls")}><HeaderIcon name="phone" /></button>
          <button type="button" className="active-header-button" aria-label="Video call" title="Video call" onClick={() => onVideoCall ? onVideoCall() : setComingSoon("Video calls")}><HeaderIcon name="video" /></button>
          <button type="button" className="active-header-button" aria-label="Search in conversation" title="Search" onClick={() => onSearch ? onSearch() : setComingSoon("Conversation search")}><HeaderIcon name="search" /></button>
          <ConversationMenu conversation={conversation} onViewInfo={() => setInfoOpen(true)} onSearch={onSearch ?? (() => setComingSoon("Conversation search"))} onClearConversation={onClearConversation} />
        </div>
      </header>
      <ConversationInfoPanel key={`${conversation.id}:${conversation.updatedAt ?? ""}`} conversation={conversation} open={infoOpen} onClose={() => setInfoOpen(false)} currentUserId={currentUserId} onChanged={onConversationChanged} onLeave={onLeaveGroup} />
      <ComingSoonDialog feature={comingSoon} open={!!comingSoon} onClose={() => setComingSoon("")} />
    </>
  );
}
