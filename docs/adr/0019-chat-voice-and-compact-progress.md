# Chat voice and compact booking progress

## Context

The chat window showed the whole booking summary, the step pills, the choices and the messages at once, so on a phone it was hard to tell what to do next. Elderly and busy customers also asked to talk to the bot instead of typing.

## Decision

- The booking progress card is one line ("Step 3 of 8 · time") with a thin progress bar. The full booking details sit in a collapsible section that opens by itself only while a time is awaited or when the customer must confirm. Change-links inside it still send the same chat messages.
- Chat text uses rem units so the A+/A− text size control (ADR 0010) scales the chat too.
- Voice uses the browser's Web Speech API, with no server or third-party service: dictation (`SpeechRecognition`, language follows the site language, `vi-VN` or `en-US`) fills the message box and the customer still presses Send; reading replies aloud (`speechSynthesis`) is off by default, remembered in `localStorage`, strips markdown first, and never reads the history that was already on screen when the window opened.
- The mic and speaker buttons appear only where the browser supports them (Chrome, Edge and Safari do; Firefox has no recognition), so unsupported browsers see no broken controls. Audio never leaves the browser except as the browser vendor's own recognition service handles it.
