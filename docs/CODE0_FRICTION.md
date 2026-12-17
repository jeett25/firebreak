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

11. **Chat treated a comment's claim as fact.** When explaining the code, it
    said a limitation was documented "in the README's Known limitations". The
    README didn't exist; only a code comment mentioned it. All 23 line
    references in the same answer were exact, which makes the one unverified
    claim easy to miss. Marking statements it checked versus statements it
    inferred would help.

12. **Hand-off between agents lost data.** The Test Writer's report reached the
    lead agent cut off partway through a file. The lead agent recovered it by
    reading the specialist's raw transcript, which worked but took extra time
    and an extra permission prompt.
13. **Permission prompts don't say whose file it is.** I was asked to allow a
    Bash command that read
    `~/Library/Application Support/Code/User/globalStorage/frigga.code0/agent-sessions/....jsonl`.
    That is Code0's own internal state, but the prompt looked the same as one
    touching my project. A label such as "Code0 internal file" would make it an
    easy yes.
14. **Good: it noticed files it hadn't touched.** It pointed out that the `docs/`
    files showed as changed and that it hadn't edited them, instead of quietly
    including them in its summary. That made reviewing its changes easy.
15. **Good: the Bug Hunter separated findings from fixes.** It ranked findings
    by severity, gave each a confidence level and an exact sequence of steps to
    reproduce it, listed what it had ruled out, and said where something was a
    product decision rather than a bug. It found a real business-rule bypass
    that my own tests had missed.
16. **It said it hadn't executed anything.** It marked finding 1 "confirmed by
    reading, not executed". Being honest about that is good, but a one-click
    "turn this reproduction into a failing test" would close the loop between
    the bug report and the proof.
17. **Generated UI follows generic conventions, not the project's own.** The
    component reused the right tokens but added tracked uppercase labels and
    jargon like "MTTA · 30d", which no other screen in the app uses. Code0
    indexes components and tokens, but not the copy and typography conventions
    of the existing UI. Reading a few sibling components for tone before
    writing would fix this.
18. **Good: it noticed a server bug while doing a client task, and didn't fix
    it uninvited.** It stayed inside the two files I allowed and reported the
    wrong "awaiting postmortem" count separately.
19. **Good: the security review read library internals to settle questions.**
    For the logging and JWT findings it opened `node_modules` source instead of
    relying on what libraries usually do. One finding came out "real", the
    other "not exploitable today", each with the evidence.
20. **Severity labels don't account for deployment context.** The rate-limit
    finding was "Medium (confirmed)", but it only applies behind a proxy, and
    locally there isn't one. A "depends on deployment" tag would help someone
    triaging a long report.
21. **Good: the module graph was readable on the first try.** The legend,
    colour per top-level folder and "arrow points at what is depended on" made
    the dependency direction clear without any setup. The only setup cost was
    pushing to a remote first (see item 9).
