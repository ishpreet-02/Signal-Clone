export type EmojiCategoryId =
  | "smileys"
  | "gestures"
  | "hearts"
  | "animals"
  | "food"
  | "activities"
  | "travel"
  | "objects";

export type EmojiEntry = {
  emoji: string;
  name: string;
  keywords: string;
  category: EmojiCategoryId;
};

export const EMOJI_CATEGORIES: Array<{
  id: EmojiCategoryId;
  label: string;
  icon: string;
}> = [
  { id: "smileys", label: "Smileys", icon: "😀" },
  { id: "gestures", label: "Gestures", icon: "👋" },
  { id: "hearts", label: "Hearts", icon: "❤️" },
  { id: "animals", label: "Animals & Nature", icon: "🌿" },
  { id: "food", label: "Food & Drink", icon: "☕" },
  { id: "activities", label: "Activities", icon: "🎉" },
  { id: "travel", label: "Travel & Places", icon: "🚀" },
  { id: "objects", label: "Objects & Symbols", icon: "💡" },
];

export const EMOJI_CATALOG: EmojiEntry[] = [
  // Smileys
  { emoji: "😀", name: "Grinning Face", keywords: "smile happy grin joy", category: "smileys" },
  { emoji: "😃", name: "Grinning Face Big Eyes", keywords: "happy smile cheer", category: "smileys" },
  { emoji: "😄", name: "Grinning Smiling Eyes", keywords: "happy laugh smile", category: "smileys" },
  { emoji: "😁", name: "Beaming Face", keywords: "grin teeth happy", category: "smileys" },
  { emoji: "😆", name: "Squinting Laugh", keywords: "haha lol laugh", category: "smileys" },
  { emoji: "😅", name: "Sweat Smile", keywords: "nervous relief phew", category: "smileys" },
  { emoji: "🤣", name: "Rolling Laughing", keywords: "rofl lol hilarious", category: "smileys" },
  { emoji: "😂", name: "Tears of Joy", keywords: "laugh cry lol funny", category: "smileys" },
  { emoji: "🙂", name: "Slightly Smiling", keywords: "ok fine smile", category: "smileys" },
  { emoji: "🙃", name: "Upside Down Face", keywords: "silly sarcasm", category: "smileys" },
  { emoji: "😉", name: "Winking Face", keywords: "wink flirt joke", category: "smileys" },
  { emoji: "😊", name: "Smiling Eyes", keywords: "blush warm happy", category: "smileys" },
  { emoji: "😇", name: "Halo Smile", keywords: "angel innocent good", category: "smileys" },
  { emoji: "🥰", name: "Smiling Hearts", keywords: "love adore crush", category: "smileys" },
  { emoji: "😍", name: "Heart Eyes", keywords: "love amazing crush", category: "smileys" },
  { emoji: "🤩", name: "Star Struck", keywords: "wow excited stars", category: "smileys" },
  { emoji: "😘", name: "Blowing Kiss", keywords: "kiss love affection", category: "smileys" },
  { emoji: "😋", name: "Savoring Food", keywords: "yum delicious tasty", category: "smileys" },
  { emoji: "😛", name: "Tongue Out", keywords: "playful silly joke", category: "smileys" },
  { emoji: "😜", name: "Winking Tongue", keywords: "crazy fun joke", category: "smileys" },
  { emoji: "🤪", name: "Zany Face", keywords: "goofy wild silly", category: "smileys" },
  { emoji: "🤨", name: "Raised Eyebrow", keywords: "skeptical doubt hmm", category: "smileys" },
  { emoji: "🧐", name: "Monocle", keywords: "inspect curious smart", category: "smileys" },
  { emoji: "🤓", name: "Nerd Face", keywords: "glasses geek smart", category: "smileys" },
  { emoji: "😎", name: "Sunglasses", keywords: "cool awesome chill", category: "smileys" },
  { emoji: "🥳", name: "Partying Face", keywords: "party celebrate birthday", category: "smileys" },
  { emoji: "😏", name: "Smirking Face", keywords: "smug sly smirk", category: "smileys" },
  { emoji: "😒", name: "Unamused", keywords: "annoyed meh side eye", category: "smileys" },
  { emoji: "😔", name: "Pensive", keywords: "sad down quiet", category: "smileys" },
  { emoji: "😌", name: "Relieved", keywords: "calm peaceful sigh", category: "smileys" },
  { emoji: "😴", name: "Sleeping Face", keywords: "sleep tired zzz night", category: "smileys" },
  { emoji: "😷", name: "Face with Mask", keywords: "sick doctor mask", category: "smileys" },
  { emoji: "🤒", name: "Thermometer", keywords: "fever sick ill", category: "smileys" },
  { emoji: "🤯", name: "Exploding Head", keywords: "mind blown shock wow", category: "smileys" },
  { emoji: "😳", name: "Flushed Face", keywords: "embarrassed shy blush", category: "smileys" },
  { emoji: "🥺", name: "Pleading Face", keywords: "please puppy eyes cute", category: "smileys" },
  { emoji: "😢", name: "Crying Face", keywords: "sad tear cry", category: "smileys" },
  { emoji: "😭", name: "Loudly Crying", keywords: "sob sad upset", category: "smileys" },
  { emoji: "😤", name: "Steam From Nose", keywords: "frustrated proud hmph", category: "smileys" },
  { emoji: "😠", name: "Angry Face", keywords: "mad angry annoyed", category: "smileys" },
  { emoji: "🤔", name: "Thinking Face", keywords: "think wonder question hmm", category: "smileys" },
  { emoji: "🫡", name: "Saluting Face", keywords: "salute yes sir respect", category: "smileys" },
  { emoji: "🤗", name: "Hugging Face", keywords: "hug warm friendly", category: "smileys" },
  { emoji: "🤭", name: "Hand Over Mouth", keywords: "oops giggle shy", category: "smileys" },
  { emoji: "🫠", name: "Melting Face", keywords: "hot embarrassed melt", category: "smileys" },

  // Gestures
  { emoji: "👋", name: "Waving Hand", keywords: "hello hi bye wave", category: "gestures" },
  { emoji: "🤚", name: "Raised Back Hand", keywords: "stop hand wave", category: "gestures" },
  { emoji: "👌", name: "OK Hand", keywords: "ok perfect nice good", category: "gestures" },
  { emoji: "✌️", name: "Victory Hand", keywords: "peace two v", category: "gestures" },
  { emoji: "🤞", name: "Crossed Fingers", keywords: "luck hope wish", category: "gestures" },
  { emoji: "🫶", name: "Heart Hands", keywords: "love care thank you", category: "gestures" },
  { emoji: "👍", name: "Thumbs Up", keywords: "yes like agree ok approve", category: "gestures" },
  { emoji: "👎", name: "Thumbs Down", keywords: "no dislike reject", category: "gestures" },
  { emoji: "👏", name: "Clapping Hands", keywords: "applause bravo congrats", category: "gestures" },
  { emoji: "🙌", name: "Raising Hands", keywords: "hooray celebrate praise", category: "gestures" },
  { emoji: "🤝", name: "Handshake", keywords: "deal agree welcome", category: "gestures" },
  { emoji: "🙏", name: "Folded Hands", keywords: "please thanks pray namaste", category: "gestures" },
  { emoji: "💪", name: "Flexed Biceps", keywords: "strong gym power effort", category: "gestures" },
  { emoji: "✍️", name: "Writing Hand", keywords: "write note draft", category: "gestures" },
  { emoji: "👀", name: "Eyes", keywords: "look watch see peek", category: "gestures" },

  // Hearts & Sparks
  { emoji: "❤️", name: "Red Heart", keywords: "love heart romance", category: "hearts" },
  { emoji: "🧡", name: "Orange Heart", keywords: "love heart warm", category: "hearts" },
  { emoji: "💛", name: "Yellow Heart", keywords: "love friend gold", category: "hearts" },
  { emoji: "💚", name: "Green Heart", keywords: "love nature green", category: "hearts" },
  { emoji: "💙", name: "Blue Heart", keywords: "love signal blue", category: "hearts" },
  { emoji: "💜", name: "Purple Heart", keywords: "love purple", category: "hearts" },
  { emoji: "🖤", name: "Black Heart", keywords: "dark heart", category: "hearts" },
  { emoji: "🤍", name: "White Heart", keywords: "pure white heart", category: "hearts" },
  { emoji: "💔", name: "Broken Heart", keywords: "sad heartbreak", category: "hearts" },
  { emoji: "💕", name: "Two Hearts", keywords: "love affection cute", category: "hearts" },
  { emoji: "💖", name: "Sparkling Heart", keywords: "love shine sparkle", category: "hearts" },
  { emoji: "💯", name: "Hundred Points", keywords: "100 perfect keep it real", category: "hearts" },
  { emoji: "✨", name: "Sparkles", keywords: "magic clean shine star", category: "hearts" },
  { emoji: "🔥", name: "Fire", keywords: "lit hot awesome flame", category: "hearts" },
  { emoji: "💥", name: "Collision", keywords: "boom bang power", category: "hearts" },

  // Animals & Nature
  { emoji: "🐶", name: "Dog Face", keywords: "puppy pet dog", category: "animals" },
  { emoji: "🐱", name: "Cat Face", keywords: "kitty pet cat", category: "animals" },
  { emoji: "🦊", name: "Fox", keywords: "fox clever animal", category: "animals" },
  { emoji: "🐼", name: "Panda", keywords: "bear cute panda", category: "animals" },
  { emoji: "🦁", name: "Lion", keywords: "lion king wild", category: "animals" },
  { emoji: "🦋", name: "Butterfly", keywords: "nature fly insect", category: "animals" },
  { emoji: "🌿", name: "Herb", keywords: "plant leaf nature green", category: "animals" },
  { emoji: "🌸", name: "Cherry Blossom", keywords: "flower pink spring", category: "animals" },
  { emoji: "🌻", name: "Sunflower", keywords: "flower yellow sun", category: "animals" },
  { emoji: "☀️", name: "Sun", keywords: "sunny bright morning weather", category: "animals" },
  { emoji: "🌙", name: "Crescent Moon", keywords: "night sleep moon", category: "animals" },
  { emoji: "⭐", name: "Star", keywords: "favorite star gold", category: "animals" },
  { emoji: "🌈", name: "Rainbow", keywords: "colors weather pride", category: "animals" },
  { emoji: "🌧️", name: "Cloud with Rain", keywords: "rain weather umbrella", category: "animals" },

  // Food & Drink
  { emoji: "☕", name: "Hot Beverage", keywords: "coffee tea morning cafe", category: "food" },
  { emoji: "🍵", name: "Teacup", keywords: "tea matcha green warm", category: "food" },
  { emoji: "🍕", name: "Pizza", keywords: "pizza slice food dinner", category: "food" },
  { emoji: "🍔", name: "Hamburger", keywords: "burger lunch food", category: "food" },
  { emoji: "🌮", name: "Taco", keywords: "taco mexican food", category: "food" },
  { emoji: "🍜", name: "Steaming Bowl", keywords: "noodles ramen lunch", category: "food" },
  { emoji: "🍰", name: "Shortcake", keywords: "cake dessert birthday sweet", category: "food" },
  { emoji: "🍩", name: "Doughnut", keywords: "donut sweet snack", category: "food" },
  { emoji: "🍎", name: "Red Apple", keywords: "fruit apple healthy", category: "food" },
  { emoji: "🥑", name: "Avocado", keywords: "fruit healthy toast", category: "food" },
  { emoji: "🥤", name: "Cup with Straw", keywords: "drink soda juice", category: "food" },
  { emoji: "🥂", name: "Clinking Glasses", keywords: "cheers toast celebrate", category: "food" },

  // Activities
  { emoji: "🎉", name: "Party Popper", keywords: "celebrate congrats party", category: "activities" },
  { emoji: "🎊", name: "Confetti Ball", keywords: "celebrate party fest", category: "activities" },
  { emoji: "🎈", name: "Balloon", keywords: "birthday party float", category: "activities" },
  { emoji: "🎁", name: "Wrapped Gift", keywords: "present birthday surprise", category: "activities" },
  { emoji: "🏆", name: "Trophy", keywords: "win champion prize award", category: "activities" },
  { emoji: "🎯", name: "Bullseye", keywords: "target goal focus hit", category: "activities" },
  { emoji: "🎮", name: "Video Game", keywords: "game play controller", category: "activities" },
  { emoji: "🎵", name: "Musical Note", keywords: "music song audio", category: "activities" },
  { emoji: "🎬", name: "Clapper Board", keywords: "movie cinema film", category: "activities" },
  { emoji: "⚽", name: "Soccer Ball", keywords: "football sport game", category: "activities" },
  { emoji: "🏀", name: "Basketball", keywords: "sport ball hoop", category: "activities" },
  { emoji: "🏃", name: "Person Running", keywords: "run jog exercise hurry", category: "activities" },

  // Travel & Places
  { emoji: "🚀", name: "Rocket", keywords: "launch deploy ship fast space", category: "travel" },
  { emoji: "✈️", name: "Airplane", keywords: "flight travel trip vacation", category: "travel" },
  { emoji: "🚗", name: "Automobile", keywords: "car drive commute", category: "travel" },
  { emoji: "🚆", name: "Train", keywords: "rail transit commute", category: "travel" },
  { emoji: "🏠", name: "House", keywords: "home house stay", category: "travel" },
  { emoji: "🏢", name: "Office Building", keywords: "work office company", category: "travel" },
  { emoji: "🌍", name: "Globe Europe Africa", keywords: "world earth global", category: "travel" },
  { emoji: "⛰️", name: "Mountain", keywords: "hike nature trip", category: "travel" },
  { emoji: "🏖️", name: "Beach", keywords: "vacation summer sand", category: "travel" },
  { emoji: "📍", name: "Round Pushpin", keywords: "location pin map place", category: "travel" },

  // Objects & Symbols
  { emoji: "💡", name: "Light Bulb", keywords: "idea tip think bright", category: "objects" },
  { emoji: "💻", name: "Laptop", keywords: "computer code work dev", category: "objects" },
  { emoji: "📱", name: "Mobile Phone", keywords: "phone smartphone call", category: "objects" },
  { emoji: "📷", name: "Camera", keywords: "photo picture camera", category: "objects" },
  { emoji: "📝", name: "Memo", keywords: "note write list task", category: "objects" },
  { emoji: "📎", name: "Paperclip", keywords: "attach file link", category: "objects" },
  { emoji: "📅", name: "Calendar", keywords: "date schedule meeting event", category: "objects" },
  { emoji: "⏰", name: "Alarm Clock", keywords: "time reminder deadline", category: "objects" },
  { emoji: "🔔", name: "Bell", keywords: "notification alert ring", category: "objects" },
  { emoji: "🔒", name: "Locked", keywords: "security privacy lock safe", category: "objects" },
  { emoji: "🔑", name: "Key", keywords: "access auth key unlock", category: "objects" },
  { emoji: "✅", name: "Check Mark Button", keywords: "done yes check verified", category: "objects" },
  { emoji: "❌", name: "Cross Mark", keywords: "no cancel wrong fail", category: "objects" },
  { emoji: "⚠️", name: "Warning", keywords: "alert caution warn", category: "objects" },
  { emoji: "❓", name: "Question Mark", keywords: "help ask question", category: "objects" },
];

export function insertTextAtSelection(
  currentText: string,
  selectionStart: number,
  selectionEnd: number,
  inserted: string,
  maxLength = 10000,
): { nextText: string; nextCursor: number } {
  const safeStart = Math.max(0, Math.min(selectionStart, currentText.length));
  const safeEnd = Math.max(safeStart, Math.min(selectionEnd, currentText.length));
  const candidate =
    currentText.slice(0, safeStart) + inserted + currentText.slice(safeEnd);
  if (candidate.length > maxLength) {
    return { nextText: currentText, nextCursor: safeEnd };
  }
  return {
    nextText: candidate,
    nextCursor: safeStart + inserted.length,
  };
}
