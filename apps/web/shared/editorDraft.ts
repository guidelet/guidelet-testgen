/** Code currently in the submission editor, so the chat tutor can read it. */
type Draft = { chatId: string; language: string; source: string };

let current: Draft | null = null;

export function setEditorDraft(draft: Draft | null) {
  current = draft;
}

export function getEditorDraft(chatId: string): { language: string; source: string } | null {
  if (!current || current.chatId !== chatId || !current.source.trim()) return null;
  return { language: current.language, source: current.source };
}
