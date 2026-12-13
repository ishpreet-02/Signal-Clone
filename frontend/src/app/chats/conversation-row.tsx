import Link from "next/link";
import AvatarImage from "../avatar-image";

export type ConversationRowData = {
  id: string;
  name: string;
  avatarUrl: string | null;
  isGroup?: boolean;
  latestMessage: string | null;
  timestamp: string;
  unreadCount: number;
  selected: boolean;
  previewPrefix?: string;
};

export default function ConversationRow({
  conversation,
  onPrefetch,
}: {
  conversation: ConversationRowData;
  onPrefetch?: () => void;
}) {
  return (
    <Link
      href={`/chats/${conversation.id}`}
      className={`conversation-row${conversation.selected ? " is-selected" : ""}${conversation.unreadCount > 0 ? " has-unread" : ""}`}
      aria-current={conversation.selected ? "page" : undefined}
      onMouseEnter={onPrefetch}
      onFocus={onPrefetch}
    >
      <span className="conversation-avatar">
        <AvatarImage src={conversation.avatarUrl} name={conversation.name} size={48} isGroup={Boolean(conversation.isGroup)} />
      </span>
      <span className="conversation-row-copy">
        <span className="conversation-row-title"><strong>{conversation.name}</strong><time>{conversation.timestamp}</time></span>
        <span className="conversation-row-preview"><span>{conversation.latestMessage ? `${conversation.previewPrefix ?? ""}${conversation.latestMessage}` : ""}</span>{conversation.unreadCount > 0 && <b>{conversation.unreadCount}</b>}</span>
      </span>
    </Link>
  );
}
