# Code0 friction log

Raw notes taken while building Sevline with Code0 (CodeZero AI IDE). These feed
the product report for the PM assessment. Each entry: what happened, and why it
mattered.

## Setup

1. **A fresh Marketplace install gave an outdated version.** VS Code installed
   v2.1.0 while v2.3.4 was current (released the day before). Nothing said a
   newer version existed.
2. **The "too old" message gave no way to fix it.** The Files sidebar said
   "This copy of CodeZero is too old for the server. Update it to see your
   organisation's repositories." There was no update button or link. I had to
   find the version number myself and force-install
   `code --install-extension frigga.code0@2.3.4 --force`.
3. **The chat tab stayed blank, and Code0 couldn't tell me why.** VS Code
   showed "Error loading webview: Could not register service worker:
   InvalidStateError". This turned out to be VS Code's own webview cache, not
   Code0: a Markdown preview was blank too, and deleting
   `~/Library/Application Support/Code/Service Worker` fixed it. It probably
   broke when the extension was swapped while VS Code was running. Code0 isn't
   at fault, but from the user's side the product simply looked broken. A
   "chat didn't load? try this" fallback in the sidebar would have saved about
   20 minutes.
4. **No fallback when the main view fails.** While the chat tab was blank,
   the sidebar gave no sign that anything was wrong and no other route to the
   chat.
5. **No clear "what now" after logging in.** Once signed in and with the folder
   showing in Files, there was no pointer to chat, indexing status or the agent
   setup. Finding the next step meant reading the Marketplace page for command
   names.
6. **Labels are truncated in the sidebar.** "this folder open…", "Add a
   repositor…", "eslint.config.js lo…" are cut off at the default sidebar width,
   and "this folder" doesn't show the repository name.

7. **The real reason for the "too old" message was only in the log.** The
   CodeZero output log said the backend refused the request with HTTP 426 and
   needed 2.2.3 (build 47) or newer. The sidebar showed the message but not the
   required version, which was the one detail needed to fix it.
8. **Repository discovery is slow and scans far more than the open folder.** The
   log shows each refresh finding "13 local repositories (3 with a remote)" and
   taking 17 to 47 seconds. Once it stopped early: "search stopped early — ran
   out of time. Narrow code0.repoScanRoots or lower code0.repoScanDepth." I only
   wanted the folder I had open.
9. **The requirement for a git remote appears only after setup.** A local-only
   repo shows "This repository has no remote, so it cannot join your team's
   graph. Push it somewhere first." A new project usually has no remote yet, and
   nothing in onboarding mentions this.
10. **The log showed success while the UI showed nothing.** It said "startup:
    opened the chat" and "auth: authenticated" while the chat was blank, so
    the log alone couldn't explain the failure (see item 3).

## During development

<!-- Add entries as they happen: what you tried, what got in the way, what helped. -->
