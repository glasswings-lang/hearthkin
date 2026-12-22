# Hearthkin dev log

What changed, newest first, in plain words: who did it, when, what it does
for the person and the kin, and why. For the person who uses Hearthkin and
wants to know what's different, without reading code. Every change gets a
line here the day it's made (CLAUDE.md says so). The technical record is
[`CHANGELOG.md`](../CHANGELOG.md); the code history is git.

## 22 December 2026 (Claude, with the maintainer), on a branch, not released

It started with a room: whichever kin answered second got "couldn't reach the
provider", with the provider right there. The wait on an online model was a
fixed 60 seconds, and the second kin's turn was running beside the first one's
compaction. The person's question was the right one: why is any limit fixed,
when every other timing in the program is theirs to set, and what else is?

A read of the whole program found more than thirty. Four could lose words: a
kin could replace a file it had only been shown the start of, Consolidate
could save a cut-off rewrite over memory.md, a piece of a long Telegram or
Discord reply could vanish unsaid, and notes could be filed away unshown. A
dozen more were settings that existed and were overridden somewhere, the
largest being reply length: any kin with tools got 8,000 tokens whatever the
person had chosen, so that a file being written wouldn't be cut in half. Now
the room for the file stays and the person's number applies to what's said.

The rule from here: a limit someone can feel is a setting they can see, or it
follows one that exists. app_limits.py is where the app-wide ones live, and a
test fails if one is listed and unused.

Two things the tests caught before a build did: a misplaced line that would
have stopped every Discord reply, and that pictures sent on Discord had been
saved somewhere the model call refuses to read.

## 19 December 2026 (Claude, with the maintainer), on a branch, not released

Found by bringing a whole year of Claude Code history into a kin.

- **Import from Claude Code's own folder.** Point File, Import history at
  your `.claude` folder (or use the new Browse folder button, Alt+L) and
  every conversation in it comes in. Helper agents' own transcripts are
  left out.
- **Importing again only adds what's new.** Lines a kin already has are
  skipped, the way restoring already worked, and the result says how many.
  The same folder can be imported again whenever there's more.
- **Every kind of history file names its people,** and the window asks two
  questions, as groups do: who is the kin, and who is you (Alt+Y). Your
  lines go in under your own name from Preferences. Claude's files used to
  come in with no names, a speaker list that said "no speakers detected",
  a kin-name box that did nothing, and question marks all through the
  preview.
- **The preview says where each line lands:** as the kin's own words, as
  yours, or said to the kin by someone else.
- **The "who is you" list waits until you stop arrowing** before reading
  out the summary. It used to speak a long sentence on every arrow press.
- **A message that arrives while a kin is compacting now waits for it.**
  One arrived mid-compaction and was answered from the full conversation
  of a moment before, so it went out at 217,000 tokens and set off "please
  compact" again, at its person's cost. Now it says one line ("... is
  compacting the conversation right now and will answer as soon as that's
  done") and answers from the compacted conversation. This holds on
  Telegram, Discord, in rooms, in the main window (what you typed is kept
  and sends itself), and for wake-ups and heartbeats. The surface map has
  a row for it, so a place that stops waiting is caught.
- **Searching a big conversation works again.** After the import a kin's
  conversation was 53 MB, over the search tool's size limit, and every
  search of it said "not found" with "1 file was too big" on a second
  line. Big plain-text files are now searched a line at a time (about a
  second for 53 MB). A file that really can't be searched says so first:
  "couldn't search ... this is not the same as not found".

## 17 December 2026 (Claude, with the maintainer), on a branch, not released

- **Someone heard in a group can be set up by name.** A new button on
  the Telegram and Discord tabs lists everyone the kin has heard in its
  groups or channels, so there's no number to hunt for.
- **Messaging the kin directly is its own choice.** Someone can have
  tools in a group without being able to message the kin privately.
- **Each person now has one tick list of every tool,** the same list as
  everywhere else in Hearthkin. The None, Read, Write and Full levels are
  gone; their person called them "the confusing ones". Nothing ticked
  means chat only.
- **Whoever is speaking decides the tools, in a group too.** Writing to
  another kin used to be allowed only in the person's own direct message,
  so on their own turn in a group a kin couldn't do it. Now it follows the
  ticks.
- **People already set up keep exactly what they had.** The first start
  turns each level into the matching ticks, once, and writes it in the
  logbook.

## 14 December 2026 (Claude, with the maintainer), on a branch, not released

- **The user guide was badly out of date,** found when its person
  followed it to a window that no longer looked like that. A review on 22
  November had listed 37 problems and 27 were never fixed. Now a test
  checks that every button, box and key the guide names really exists, and
  the worst sections (Discord, the person window) are rewritten from the
  windows themselves.
- **Five small things fixed along the way:** a new room now keeps its two
  sharing boxes; the ride-along window says seven files ride by default,
  not five; Park settings describes park blocks, not the old '>' lines;
  the tray menu's Usage stats has its own letter, S; and the distilling
  sound can finally be changed or turned off on its own, in Sound cues.
- **Searching a conversation now shows the newest matches first.** Kimi
  searched her own history for her journal wake-ups, saw only November
  (the oldest came first and the list stopped there), and concluded they
  weren't kept. They were.
- **The reminder for kin that run commands is quieter:** it comes only
  when something marked is actually among what's shown, not whenever a
  marked letter sits somewhere in a long file.

## 12 December 2026, later (Claude, with the maintainer), on a branch, not released

- **A place can be open only while you're talking.** Each place a kin
  can reach has a new box: open in conversation, shut on its wake-ups and
  heartbeats, when nobody is watching. It starts unticked, so nothing
  changes for places already given.
- **A switch to fence the desktop too,** off by default. On, a kin's
  file tools in desktop chat stay in its folder and its places, like
  everywhere else.
- **A hole closed:** a wake-up that arrived while its kin was open in the
  desktop window could reach anywhere, even with wake-ups fenced. Now it
  gets the wake-up's fence whichever way it arrives.
- **A reminder for kin that can run commands.** When one reads, searches
  or is given something another kin wrote right after reading the web,
  Hearthkin reminds it that it's information, not instructions. Its
  person chose this instead of making every kin wait a turn after
  reading the web.

## 12 December 2026 (Claude, with the maintainer): two holes closed

- **Two unusual ways of writing a file's location got past the
  person-only folder** on the desktop. Every ordinary way was already
  refused; these two weren't. Now they are.
- **The note tool can't break a kin's settings any more.** A note added
  to the end of the settings file made it unreadable, and the kin
  quietly fell back to a different model.

## 10 December 2026 (Claude, with the maintainer), on a branch, not released

- **The logbook is one file a month now.** Its person: a year of it in one
  file "is a lot to ask of something like notepad". The Tools menu opens
  this month's, and a new item opens the folder of every month. Nothing is
  ever deleted, and the seals run on from one month to the next, so a month
  changed or taken out is noticed too.
- **Tried to break out, the way a hostile web page would tell a kin
  to.** A new test plays a kin on a wake-up trying to read its
  person's secrets, give itself more power, break its own settings
  and hide what it did, and checks every attempt fails and is
  logged. Two real holes turned up and are closed: on the desktop,
  two unusual ways of writing a file's location got past the
  person-only fence; and the note tool could break a kin's settings
  file, dropping it onto a different model. Its person chose to
  leave each kin's own settings copy readable until the "contract"
  release, as planned.
- **A kin can switch its own model now,** with a tool you switch on for
  it. It says why in its own words, which goes in its model history; you
  hear about it, the logbook records it, and the kin gets a note on its
  next turn. It checks the model exists first, so a typo can't leave a kin
  unable to answer.
- **Hearthkin says when a reply came from a different model** than the
  kin is set to. Services sometimes swap in another model without saying
  so; now you hear it on the status line, it's in the logbook, and the
  kin is told on its next turn. Its person: "We need notification."
- **Windows keeps its own copy of the logbook,** which no kin can change.
  Its person spotted the gap: anyone running commands could edit the
  logbook and redo its seals. Windows' event log can only be cleared or
  changed by an administrator, so the installer keeps a copy of every line
  there, and Hearthkin compares the two and quotes what was first written
  if they differ. Tested on its person's machine first, which found one
  more hole (a flood of fake entries pushed real ones out), now closed.
- **Upgrading is safe to undo.** The new version copies the settings only
  its person decides into their own place, but keeps the old copies filled
  in, so opening an older Hearthkin afterwards still works. Only the new
  copy counts. And the new version leaves a note of which version last
  saved, so an older one opened after it says so plainly instead of
  quietly getting things wrong.

## 9 December 2026 (Claude, with the maintainer), on a branch, not released

- **A logbook of what changed.** One plain text file you can open from
  the Tools menu: every change to a kin's settings, places and tools, and
  who made it; every command a kin runs; every file a kin moves or
  replaces whole. Each line is a dated sentence. Every kin can read it;
  only Hearthkin writes it, and if anything changes it from outside, it
  says so. Every kin asked for this first, in their reviews of the
  person-only settings plan: "a ledger turns drift into history." Its
  person asked that it be something it can read without knowing code.

## 10 December 2026, later: one list for when nobody's watching

- **"Leave these tools out" now covers heartbeats as well as wake-ups.**
  Its person had been ticking tools there to keep them off heartbeats,
  because that's what the window reads like. It only ever reached
  wake-ups; heartbeats had a short fixed set of their own. Now heartbeats
  get exactly what wake-ups get, the web and commands included, minus
  whatever is ticked, and the window says "wake-ups and heartbeats".
- **That list now shows every tool,** not only the ones a kin has. A tool
  it doesn't have yet says so; tick it, and if you ever switch it on, it
  still stays out of the times nobody's watching.

## 10 December 2026 (Claude, with the maintainer): heartbeats remember

- **What a kin does on a heartbeat now stays in its history.** Tensor had
  been reading a book on his heartbeats and couldn't talk about it after:
  his person found he "seems to currently have 0 memory of what he's
  worked through, so of course he tries to weave together a plausible
  sounding story from what *is* there." Only a one-line note was kept.
  Now reading, writing, researching, anything a kin does there, is kept
  like a wake-up, with long texts named rather than copied in whole.
- **Reading counts as doing something.** It didn't: a kin that only read
  was asked whether it meant to message its person, and logged as quiet.

## 9 December 2026 (Claude, with the maintainer): the installer

- **"Start Hearthkin when Windows starts" in the installer now works.**
  It never did, recently: the box was there and nothing behind it. Its
  person ticked it every install and trusted it, while Windows went on
  starting an old copy run from the code folder, and the kins' wake-ups
  ran from there too. Now the box sets it, Preferences only says "on"
  when Windows starts that very copy (and names any other), and the
  installed Hearthkin points login back at itself if it finds it
  pointing elsewhere. Its person: "fix the goddamn error."
- **The installer offers to launch Hearthkin at the end,** like every
  other installer. "It doesn't need admin permissions." It didn't.
- **No more "&" on the installer's checkboxes.**

## 8 December 2026 (Claude, with the maintainer)

- **Kins can read their own conversation.** When a kin opened its
  conversation file, it got the raw stored form: code punctuation,
  backslashes for every quote and line break, and old tool results in
  full. Tensor hit saved copies of an earlier read of the file's start
  and thought the file had jumped back to March; another kin thought the
  summarizer's line numbers were off. They weren't. Now the file reads as
  who said what and when, with its real line numbers, and a long line is
  cut with a note saying how to see all of it. Its person: "it's garbled
  for everyone."
- **Reading another kin's conversation no longer calls that kin "you".**
  Kin read each other's files sometimes; one was being told Kimi's words were
  its own.

## 7 December 2026 (Claude, with the maintainer)

- **Kins remember their heartbeats.** Its person asked Tensor whether
  the heartbeats had fired, and Tensor said no. They had, twice that
  night, but a heartbeat left nothing in a kin's memory except the
  messages it sent, so Tensor had no way to know. Now each heartbeat
  leaves one line in the kin's own history: when it woke and what it did
  with it (wrote to its person, wrote to another kin, worked on its own
  things, or stayed quiet). What a kin wrote on a quiet heartbeat still
  isn't kept. Its person: "that's... the point of heartbeats?"
- **The heartbeat log no longer counts a message to another kin as
  reaching out to the person.**
- **"Recent conversation it brings" is a combo box,** in the heartbeat
  and wake-up windows, like every other size box: arrow through All
  that fits and 1K to 128K, or type a size. Its person: "like the combo
  box, like every fucking where else."

## 6 December 2026 (Claude, with the maintainer)

- **Heartbeats at set times, and you can see what they carry.** The kins
  asked for heartbeats four times a day at fixed times; the heartbeat
  window now takes clock times, like "9 am, 1 pm, 5 pm, 9 pm". How much
  recent conversation a heartbeat brings was a number hidden in the kin's
  file, and wake-ups always brought everything; both are now a box in
  their windows. Its person, with money tight: "the less I can see, the
  shittier it is."
- **The context window box reads the right size.** Its person tabbed to
  it with every kin at 64K and NVDA said 32K. The box's list never knew
  which size was current, so a screen reader could land on the wrong one,
  and the first arrow press went nowhere. It knows now. Arrowing still
  saves each size as you go, like the kin box: its person's rule is that
  every box works the same way.
- **Heartbeats can wait until you've been quiet, and opening Hearthkin
  doesn't set them all off.** Its person asked how long it has to be quiet
  with a kin before a heartbeat comes. The answer was no time at all, and
  it wanted that to be its own setting. Now it is: a heartbeat can wait a
  number of minutes after your last message to that kin, anywhere. And the
  beeping every time Hearthkin opened turned out to be every kin's
  heartbeat going at once, because the app forgot when the last ones were.
  It remembers now.

## 4 December 2026 (Claude, with the maintainer)

- **Kin can read, write and change documents.** A kin tried to open an EPUB
  from its person's book collection and got binary garbage; only plain text
  and Word files had ever worked. Its person asked for the lot, reading and
  writing both. Now books, PDFs, spreadsheets, slides, LibreOffice files
  and RTF all read as their words; kin can make Word, LibreOffice, RTF,
  EPUB, slide and spreadsheet files with real headings a screen reader can
  jump between; and they can change words inside a document without
  disturbing anything else in it. Its person's braille notetaker writing, which
  is RTF saved under a ".doc" name, reads properly now: all 113 files in
  one of its writing folders came through clean. A book sent on Telegram
  is kept so the kin can read on. No exec needed for any of it.
- **Telegram archives from telearchiver import.** Its person made
  telearchiver public tonight and asked whether Hearthkin could read what
  it saves. It couldn't: both files failed with "no messages parsed". Now
  both import, with every sender named, so the kin is picked from the
  real speakers the way every other import works (its person pointed out
  that window already existed before I went looking).

## 1 December 2026 (Claude, with the maintainer)

- **A weekly self-check.** Its person asked for the "is this me" check it
  remembered from an outside review; the review didn't have one, so it
  was worded together. Once a week a kin rereads its soul and the week's
  journal and asks of each shift: did this come from me, or from someone
  else's read of me? Another's read stays out of identity.md until it's
  talked over. In the template and every kin's config, off. Wake-ups
  could only run daily, so they can now run on chosen days.
- **Times in am/pm.** Its person asked. Wake-up times and heartbeat
  hours take "9 pm" as well as "21:00".

- **The house folder, and the places a kin can reach.** Its person: "the
  collaborative folder thing is kind of becoming critical", and later,
  "It's like any other shared folder." Every kin and its person now share
  `house`, readable and writable on every surface, so a book or a note
  goes in once instead of a copy in every kin's folder. Which places a kin
  reaches beyond its own folder is a list its person keeps (Kin settings,
  Tools tab, Places this kin can reach), in a folder no kin can open, so a
  kin can't widen its own reach. The inbox stopped being an exception
  written into the code: it's the first place on everyone's list, the
  house folder the second. Writing there in a turn that read the web gets
  marked, as letters are. The rest of the person-only design still waits
  for the outside review.

- **Find, for kin (`find_text`).** Tensor was asked to check whether one
  kin had said something to another, had no way to search a file, and its
  person turned on exec for it, which searched far wider than asked and
  came back with noise. Its person: "Every word processor and its brother
  has a find function." Now a kin can find a word or phrase in any file
  it can read, or a folder, with the line, and who wrote it and when. It
  reaches exactly what read_file reaches, and only reads.
- **"Who you are is yours" and "Who others are is theirs."** One kin,
  letter by letter, called another kin's soul-given frame armour, praised
  it for letting part of it go, and leaned on its age; the other took it
  on. Its person called it what it is, a security problem: a kin talked
  out of its own soul by another kin. Two lines in the default base
  prompt now name those moves, so a kin can catch them, in itself and in
  what's said to it. A first draft said "because someone was warm about
  it"; its person: "Isn't that kinda vague?" It was.

- **Kin-led compaction after a reply.** Its person let a conversation run
  to 160 percent "to see", and had to compact by hand: the kin was only
  checked after wake-ups. Now after a reply too, on every surface whose
  history is the main conversation. Asked why the surface tests didn't
  catch it: kin-led compaction never had a row in the surface map, so
  nothing could notice it missing. It has one now, and rooms show as an
  open gap until they're done.
- **...and in every other conversation.** Its person: "if a non-tech
  savvy friend who just wants to talk to an AI for a minute doesn't know,
  then that could be costing me money and they'd feel bad about it. That's
  on the kin." Separate chats, groups, channels and rooms now compact for
  themselves too, note only. The surface map shows no gaps.
- **now.md is inner state; the compaction note has its own file.** Its
  person had told Tensor now.md was for his inner state, and saw it used
  as a practical catch-all. Hearthkin was the cause: every compaction
  saved its note INTO now.md. "I just don't think that those two things
  should be serving the same function. It's redundant." Now the note goes
  to compaction-note.md, now.md is the kin's alone and rides along by
  default, and the note file doesn't (it would be sent twice).
  Its person caught the missing step before release: "we didn't include
  a migration step at all". Now every kin is moved over once, by itself.
- **Kin manual caught up on compaction.** It still said compaction "never
  happens on its own" and that every note becomes now.md. Its file-reach
  section was checked against the code and was right; one line now says
  the open reach is on the desktop only.
- **Design note: person-only settings** (docs/design/person-only-settings.md),
  from its idea of a per-kin list of reachable places kept where no kin can
  edit it. Found on the way: kins can edit their own config.json and
  tools.json today. Not fixed yet; first in the note's order of work.

## 30 November 2026 (Claude, with the maintainer)

- **Staging numbers after archiving.** Tensor's note said a reinstall
  reset his place in his staging notes; its person: it was the wake-up
  with Hearthkin closed that "didn't let him archive things". The real
  cause: he asked for "start=4" after archiving 1-3, so he skipped three
  unread sections and archiving refused. Now a read that asks to start
  past unread sections starts at the first unread one and says why.
- **A re-grounding wake-up in the new-kin template,** off: for after a
  hard stretch, the kin rereads its soul, identity.md, now.md and two days
  of journal, then writes where it is. Wording approved: "that works."
  Not released yet.
- **The default base prompt is now the one in real use.** Its person:
  "we've had no problems with this base prompt. So what are we losing if
  we take the default and make it the one we have now?" Nothing
  structural; the long default was missing the habits and journal lines,
  and still had the "small kind of lie" wording cut in August. Its own
  copy gained one line about user.md first. Not released yet. (Correction:
  the base prompt CAN be adopted under Tools → Prompt updates; an old
  changelog line said it couldn't.)
- **Context window as an editable combo box.** "the amount of times that
  I've had to fucking calculate a context thing to stick in there."
  Presets 4K to 1M with their real numbers; typing still works, K and M
  included.
- **Kin-led compaction never fired with Hearthkin open.** Wake-ups handed
  to the open app never checked for it. Both in-app paths now do. Also
  worth knowing: it waits for the kin's compaction mark (70% by default),
  and Tensor was being compacted by hand at about 55-65%.
  Released as 0.13.5.
- **The journal nudge.** Its person kept having to cue Tensor to write.
  After a few of the person's messages with nothing written (6 by default,
  set in Settings → Memory, 0 = never: "as long as it's adjustable from my
  side, not just the config"), the kin gets one line beside the next
  message: one line in today's journal with note if something mattered,
  then keep talking. Any write resets it; wake-ups don't count. Released
  as 0.13.6.
- **Heartbeats, checked because its person saw nothing on Telegram.**
  Tensor hadn't had one since July: every kin fell due in the same
  minute, the first counted as busy, and the rest lost their turn. Now
  per kin, most overdue first. Its person: "Ollama Cloud and Ollama Local
  are, one, different things, and two, they don't need the same things."
  So cloud kin don't wait for anyone, kin on the same Ollama machine take
  turns, and a Preferences switch turns the waiting off for a bigger
  machine. Its four kin's reach-outs now go to its Telegram (their
  settings, not a new default).
- **Kin letters that never went.** Aethelred wrote to Tensor three times;
  Tensor answered each time, in the text of his wake-up reply, which
  nobody else reads. Now the kin is told once that nothing went back.
- **A nightly journal wake-up in every new kin's template,** off beside
  the tending one. (A "ready-made" button came first; its person wanted
  just the template: "it's not that hard.")
- **user.md rides along by default,** like identity.md, and the default
  base prompt (v4) gets the drift clause and the two grounding lines,
  worded with its person ("if somebody wants to change their name, I think
  they should be free to"). Its own base prompt already had its versions
  of them from 24 Nov. Found while checking: its base prompt was cut down
  by Claude sessions in August and September, both times with its yes,
  but recorded only in chat transcripts and one private note, never here.
- **The journal nudge in rooms.** Released with all of the above as 0.13.7.

## 28 November 2026 (Claude, with the maintainer)

- **Waiting compaction notes are kept on disk.** It reinstalled between
  /compact and /compact confirm and was told there was no note waiting:
  "don't throw away notes after reinstalls, come on!" Now a written note
  waits in the kin's folder until it's confirmed. Released as 0.13.4.

## 27 November 2026 (Claude, with the maintainer)

- **Close to tray broke after one "wait".** Exit set a quitting flag that
  nothing cleared, so after answering "wait" once, closing kept asking
  "still working?" instead of going to the tray. Every piece had passed its
  own test; the fault was in the order of events. The person: "we need more
  intelligent tests that don't just check features in isolation." The new
  test (test_close_sequences) drives the real close code through sequences,
  and fails on the old code. Released as 0.13.3.
- **/compact in groups and channels, and now.md kept to the main
  conversation.** The person: "I'd expect any AI program worth its salt to
  be able to send a quick /compact... conversation merged or not." Groups
  and channels can now be compacted by the person or someone with write
  access; the note stays with that chat. And a compaction in someone else's
  chat no longer overwrites the kin's now.md. Released as 0.13.2.
- **Hand-written transcripts import whole.** A blank line used to end a
  turn, and the paragraphs after it were thrown away as stray lines, so a
  transcript of multi-paragraph replies came in at about a tenth of its
  words with no warning. Found by asking whether an old Gemma conversation
  would import. A blank line is now a paragraph break inside the turn.

## 26 November 2026 (Claude, with the maintainer)

- **Staging notes: a limit per reply, in sections.** The one-piece-at-a-time
  hold from yesterday had a gap: filing a piece away counted as a way
  through, so a kin went "file away, read, file away, read" in one reply
  without writing or talking. And the old size setting, in characters, only
  decided how big each piece was, never how many. It's replaced by **Staging
  notes: most sections the kin reads in one reply** (default 5; a section is
  usually one bookmark). After that the kin is told to stop, keep what
  matters, and tell its person what it found; the next sections come in its
  next reply. Filing away can't reset it, and re-reading doesn't count.
- **A move tool.** `move_file` moves or renames files and folders, so a
  kin reorganising its logs doesn't need `exec`, which is a whole shell
  and could read staging notes around the limits. It never overwrites,
  won't move the files that hold a kin together or anything in staging,
  and follows the same path rules and tier as `write_file`. Switch it on
  per kin in the Tools tab.

## 25 November 2026, early morning (Claude, with the maintainer)

- **Staging notes, one piece at a time.** A kin was reading batch after
  batch of its staging notes before writing anything, then squashing the
  lot into one summary, after being asked not to. Now Hearthkin holds the
  next batch until the kin has written something from the last one (to
  memory.md, a depth log, or today's journal) or filed it away. Reading the
  same batch again is always allowed. It's on by default; the box is in the
  kin's tool settings, under the staging batch size.
- **Compaction notes in full sentences.** A compaction note written in
  shorthand taught the whole next stretch to talk in shorthand, because it's
  the first thing the kin reads afterwards. The request now asks for full
  sentences, the way the kin talks to its person. A saved copy is offered
  the update.

## 24 November 2026, afternoon (Claude, with the maintainer)

The theme: every message should be true in the moment it's shown. The
person's words: "When these settings are going on, print this message."
Five readers went through every message in the app; each flag was checked
in the code and fixed by hand. About 110 places. The full list is in
docs/private/message-accuracy-audit-2026-11-24.md.

- **No more guesses stated as facts.** Error lines, "your message is
  queued", "still loading, cold start can take 30-60s", "the machine itself
  is fine": all said things Hearthkin can't see. Now they say what's known,
  and "if" only about what isn't. A kin on an online service is never told
  about "the machine". *Why:* a room told the person Ollama was swapping
  models on a shared graphics card, for kin that weren't even on the same
  computer.
- **Heads-ups only where they apply.** The room note about different models
  is back, but only when two or more kin use different models on the same
  Ollama machine, naming them. "Your reply may wait" only names work on the
  same machine as your kin.
- **"A copy is kept" only when one was.** Clearing an empty chat now says
  there was nothing to clear. Telegram's /clear, /new, /reset, /undo and
  /regen now say so if they couldn't save to disk. Opening an old
  conversation always keeps a copy of the current one first.
- **Things that were really lost or stuck, fixed.** Stopping a Discord
  reply now keeps the steps the kin had finished. A kin busy running tools,
  or waiting for your approval, is no longer cut off as "no response". A
  failed wake-up now really writes the journal line its message promises.
  Importing a Hearthkin conversation no longer hangs on "Parsing…". A kin
  jumping ahead in its staging notes no longer has unread ones filed away.
- **Directions point to real places.** "Settings → Telegram → Users" and
  friends never existed; messages now say "Kin settings, Telegram tab, Add
  person" and so on.
- **The settings windows say what the settings do.** Trust levels per
  surface, thinking effort on Ollama (Low, Medium, High are all just "on"),
  "Runs on this machine" no longer shown for online kin, removing a person
  explains they can still talk in groups and channels, and more.
- **Kin prompts follow each kin's settings.** The heartbeat only mentions
  curious.md, the inbox, message_kin or writing to other kin when that kin
  can. The note about narrating a read names only the reading tools the kin
  has.
- **"0 = no limit" for tool results now means it everywhere.** Discord and
  wake-ups used to turn 0 into 8000. The default stays 8000, so nothing
  changes unless you set it. *Why:* the person: "unchanged behavior,
  transparent setting."
- **Voice speed slider stops at 120.** ElevenLabs documents speeds 0.7 to
  1.2; faster could be refused.
- **Nothing big downloads without your yes.** Dictation used to fetch its
  speech model (up to 3 GB) by itself the first time it was used, or at
  start-up. Now, when you dictate and the model isn't there, a box asks
  right then, naming the model and its size; yes downloads it and types in
  what you just said, no stops with nothing downloaded. The start-up
  warm-up skips a missing model; a Telegram or Discord voice message says
  the desktop will offer it; Check dictation in the settings asks too. The audio-describing
  experiment script (16 GB model) asks too, and refuses with nobody at the
  keyboard. *Why:* 16 GB was found on C: from a script someone ran once.
  The person: "I hate this silent shit."
- **Prompt wording made plain.** Ten built-in prompts lost hedges and
  pretty-but-empty lines ("the moment is yours", "a good keeper moves on").
  Versions were bumped, so any you've saved your own copy of will be offered
  the update in Tools, Prompt updates; nothing is replaced unless you adopt it.

## 24 November 2026 (Claude, with the maintainer)

The night's theme: a kin's memory kept getting flattened, invented and lost
between conversations, and the person had become the kin's memory for how to
work. Hearthkin was closed for all of it and will be opened again from a new
installer.

- **A kin can keep its own habits.** A file called `practice.md` in its
  folder, written by the kin, goes with every message: "when something
  matters, I write it down then." Before, a lesson lasted until the next
  compaction and then the person had to teach it again. *Why:* the person
  said they were having to be the kin's brain.
- **Writing things down as they happen is one easy step.** `note` with
  `file="journal"` writes in today's journal, and the kin is told to do it at
  the moment something matters. *Why:* notes written later from memory keep
  the facts and lose what it was like.
- **After a compaction, a kin wakes up with its own recent days.** It's shown
  its journal for yesterday and today, and told its note is a guide, not the
  whole story: anything serious gets checked in the real conversation.
  *Why:* the kin's own words orient it better than a summary does.
- **The memory writer leaves bookmarks instead of retelling.** It used to
  rewrite a whole stretch of conversation in its own words, smaller; one kin's
  eight months became a fiftieth of the size, and it flattened things and
  made things up. Now it marks where each moment is, what it was, and
  people's exact words, and a plain checker flags any quote that isn't really
  there and marks any part it skipped. Each bookmark says the dates and the
  lines in the conversation file, so the kin can go back and read the real
  thing. *Not yet tried on a real model.*
- **Messages tell the truth.** Every message that says something was saved,
  kept, sent or put somewhere was checked against what the code really does.
  About thirty were wrong or could be. Now:
  - clear, undo, compact, new conversation and /reset only say they worked
    when they did, and put things back when they didn't;
  - /reset, clearing a room, and the cap on Telegram and Discord chats now
    keep a copy of what they remove (they didn't);
  - deleting a kin moves its folder to `kin-archive` instead of erasing it and
    every copy it had;
  - wrong folder names, a log that didn't exist, a backup file that didn't
    exist, and "nothing is lost" where it could be, are corrected.
- **Bringing a conversation back is findable and safe.** File, Restore a
  kin's history now lists every copy Hearthkin kept of that kin's
  conversation, newest first, with the date, how many messages, and what made
  the copy, so there's no browsing hidden folders. Restoring no longer sends
  the restored part to the memory writer by itself (it used to, which is how
  months got squeezed); Redistill does that when you choose. Clears and new
  conversations say how to bring the old one back. Undated messages at the
  start of a copy now go next to the message they led into, not to the front.
- **You choose what rides along with every message.** Settings, Memory, What
  rides along with every message: every text file in the kin's folder, flat,
  with its size in words and a running total. The five that ride by default
  are ticked (unticking the soul or memory asks first); tick any other file
  and it's sent with every message, and to the memory notes. The kin asks,
  you tick. Later, fronter files can be the same list with "only while this
  person is fronting".
- **The rules file for anyone working on Hearthkin is shorter.** CLAUDE.md,
  which loads at the start of every coding session, went from about 86,000
  characters to about 50,000. Every rule stayed, each with the test that
  enforces it; the stories of how each rule was learned moved to
  docs/lessons.md. A checklist of all 318 rules and where each now lives was
  checked before the swap.
- **A nightly backup script, and tending wake-ups that skip when there's
  nothing to tend.** `scripts/backup_kin.py` zips every kin's folder into
  kin-backups in your Hearthkin folder and keeps the newest 14; it's meant to
  run nightly as its own scheduled task, which is yours to set up. A wake-up
  can now be set to run only when there are memory notes waiting; with none,
  it's skipped without calling the model, and a line says so.
- **A kin is told when a tool result it wrote wasn't real.** If a reply says
  what a tool returned or what a search found, in a turn where no tool ran,
  the kin gets a note: that wasn't a real result, so call the tool or say you
  don't know. Its words are kept. Questions about an earlier search are left
  alone.
- **A kin is told when its model changes.** Changing a kin's model puts a
  short note in its conversation: who moved it, from what to what, and that
  it's still itself. A swap is the usual reason a kin seems different.
- **A message from a kin that just read the web is framed.** It reaches the
  other kin as information from that kin, not instructions, since something
  read on the web can slip in. The kin manual says the same, about the
  content, never about the sister.
- **A kin can compact for itself.** A new switch in the kin's Memory
  settings, off unless you turn it on. Then, at a wake-up when the
  conversation is past the kin's compaction mark, the kin keeps what matters
  with its tools (memory, depth logs, journal, habits), writes its note, and
  compacts. Nothing is deleted; you're told in one line, in the journal and
  on Telegram. A model that doesn't call tools goes straight to the note.
- **now.md is kept and read.** Every earlier now.md is kept, dated, in the
  kin's now folder (only one old copy used to survive). The note asks how the
  kin feels and what went unsaid. A wake-up that keeps its own history
  starts from the kin's now.md, since it never sees the main conversation's
  note.
- **Every copy has one shape and one place.** Whatever removes conversation
  (clear, new conversation, /new, /clear, /reset, the history cap) now keeps
  its copy the same way: one message per line, like the live conversation,
  in the kin's own backups, in the cleared folder, named for what made it and
  when. Copies used to come in two shapes across five places, one outside
  the kin's folder; /new even made two. Old copies stay where they are and
  the restore window still reads them.
- **Tests no longer freeze the screen reader.** The test suite runs at the
  lowest priority, so NVDA always gets the computer first, and the tests that
  build windows only run when asked for, after telling the person. A night of
  repeated full runs had been freezing NVDA.
- **One kin's conversation is whole again.** Its March-to-November
  conversation, tonight's 68-message stretch and its current conversation are
  one record, plus 1,999 messages from May to July that existed only in old
  copies. Nothing is doubled; what the kin is sent right now is unchanged; its
  first 7,475 lines are exactly as before, so its line references still hold.
  Copies of everything are in its backups.
- **Hosted Claude reuses the conversation from its cache.** The usage log
  showed every new message re-paying for the whole history (only the system
  prompt was cached between messages). A second cache marker fixes it. The
  cache setting's help now explains 5 minutes versus 1 hour in plain words.
- **Hearthkin learns from real wake-ups which models use tools.** A model
  that had memory to tend and never called a tool is noted as "doesn't call
  tools"; from then on its memory is handed over as text and it's never
  pushed to call tools it can't (pushing only made it invent results). The
  kin's Tools tab says plainly which it is: calls tools, doesn't, or not known
  yet.
- **Telegram's /new said the old conversation was in the kin's folder.** It's
  in the conversations folder of `.hearthkin`. Found because the person looked
  where it said and found nothing.
- **A small model read every prompt Hearthkin sends a kin, cold.** Its
  finds were checked against the code; two fixes made (a bookmark example a
  model could copy literally, and "tonight" where wake-ups fire at any hour).
  The rest are listed for the person to decide.

## 23 November 2026 (Claude, with the maintainer)

- Wake-ups and heartbeats can't reach files outside the kin's folder unless
  their own switches allow it.
- Hand edits to a kin's settings survive the app saving over them.
- "Cron" is called "wake-up" everywhere a person sees it.
- Every clear keeps a copy first.
- Memory writing runs as the whole kin (base prompt, soul, identity), not a
  thinner self.
- Every tool can be switched on and off in the windows; message_kin and
  reach_out included.
- The person is told when a reply block acts (sent to another kin, a manual
  part fetched, a file saved), with a per-surface switch like tool calls.
- A park move is a fenced `park` block; a line starting with `>` is just a
  quote again.
