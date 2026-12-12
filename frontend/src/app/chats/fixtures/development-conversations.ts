import type { ChatConversation, ConversationMessage } from "../conversation-types";

const timestamp = (daysAgo: number, minutesAgo: number) => {
  const value = new Date();
  value.setDate(value.getDate() - daysAgo);
  value.setMinutes(value.getMinutes() - minutesAgo);
  return value.toISOString();
};

export type DevelopmentConversationFixture = {
  conversation: ChatConversation;
  currentUserId: string;
  messages: ConversationMessage[];
  unreadAfterMessageId?: string;
  typingUsers?: string[];
};

export const developmentConversationFixtures: Record<string, DevelopmentConversationFixture> = {
  "development-preview": {
    conversation: {
      id: "development-preview",
      name: "Study Group",
      avatarUrl: null,
      isGroup: true,
      statusText: "4 members",
      members: [
        { id: "maya", name: "Maya" },
        { id: "leo", name: "Leo" },
        { id: "nina", name: "Nina" },
        { id: "current", name: "You" },
      ],
    },
    currentUserId: "current",
    messages: [
      { id: "g-1", senderId: "maya", senderName: "Maya", text: "I added the notes from yesterday's session.", createdAt: timestamp(1, 130) },
      { id: "g-2", senderId: "current", text: "Thanks, I will read through them before the next meeting.", createdAt: timestamp(1, 110), status: "read" },
      { id: "g-3", senderId: "leo", senderName: "Leo", text: "The section on database transactions is especially useful.", createdAt: timestamp(0, 32) },
      { id: "g-4", senderId: "current", text: "Agreed. I marked a few places where we can compare the examples.", createdAt: timestamp(0, 27), status: "delivered" },
      { id: "g-5", senderId: "nina", senderName: "Nina", text: "Could we review those together tomorrow? I have a question about the nested transaction example and how SQLite handles the write lock.", createdAt: timestamp(0, 18) },
      { id: "g-6", senderId: "current", text: "Tomorrow works for me. Let's meet at 10:30 and work through it step by step.", createdAt: timestamp(0, 12), status: "sent" },
      { id: "g-7", senderId: "maya", senderName: "Maya", text: "Perfect, see you both then!", createdAt: timestamp(0, 6) },
      { id: "g-8", senderId: "current", text: "I am checking the example now.", createdAt: timestamp(0, 1), status: "sending" },
    ],
    unreadAfterMessageId: "g-4",
    typingUsers: ["Nina"],
  },
  "development-direct-preview": {
    conversation: {
      id: "development-direct-preview",
      name: "Maya Johnson",
      avatarUrl: null,
      isGroup: false,
      statusText: "online",
      phoneNumber: "+12025550104",
    },
    currentUserId: "current",
    messages: [
      { id: "d-1", senderId: "maya", senderName: "Maya", text: "Hi! Are we still meeting to study today?", createdAt: timestamp(0, 24) },
      { id: "d-2", senderId: "current", text: "Yes, I have the notes ready. I can share the outline when we meet.", createdAt: timestamp(0, 18), status: "read" },
      { id: "d-3", senderId: "maya", senderName: "Maya", text: "Sounds good. See you soon!", createdAt: timestamp(0, 9) },
    ],
  },
};
