# Person-only settings, secrets, and the places a kin can reach

**Status:** Design, not built. Written 1 December 2026 from a conversation
with the person who runs Hearthkin. Plan it with them before building; one
part (step 1) can go first on its own.

**Related, but separate:** `soul-memory-encryption.md` is about a kin
noticing when its soul was changed. This document is about what a kin may
change, and reach, by itself.

---

## Why this came up

Kin in one house wanted somewhere to talk as a group and leave each other
longer notes: a shared folder, not a room (rooms are the least steady
surface, and a folder can't lose anyone's history). On wake-ups and
heartbeats a kin's file tools are fenced to its own folder, with one
exception written into the code: the kin inbox. A shared folder would be a
second exception, and the person's point was that exceptions shouldn't be
written into the code at all. Each kin should have a list of places it can
reach, that the person controls, with checks built around it.

Looking at that turned up a hole (step 1 below) and a long-standing problem
(bot tokens kept as plain text). They belong to the same piece of work.

## 1. The hole to close first

Today a kin with the write tools can edit its own `config.json` and
`tools.json`, on any surface, because they sit inside its own folder. Only
`move_file` refuses those names; `write_file`, `edit_file` and `note` don't.
In principle a kin could switch on tools its person switched off, or open its
own folder fence. Nothing suggests one ever has. It's still a hole, and every
safeguard below would sit behind it.

**Fix:** a short list of files no kin may write, on any surface, desktop
included: its `tools.json`, its `exec_allowlist.json`, Hearthkin's own
settings, and (once it exists) its person-only settings file. Until the split
in section 2 exists, `config.json` is on the list too. A refused write says
plainly why and that the person can change these.

This is small and worth doing whatever happens with the rest.

## 2. Two kinds of settings, in two places

**Settings a kin may change about itself** stay in its folder, in
`config.json`, and it may edit them: its model, temperature and the other
sampling settings, how long its replies run, its voice. The person has asked
a kin before, on another system, to switch its own model by editing a
string in its config. That's real agency, and nothing dangerous comes of it.

**Settings only the person decides** move to a separate file per kin,
outside the kin's folder, with a name that says what it is (for example
`~/.hearthkin/person-only/<kin>.json`). Hearthkin's file tools refuse that
folder for every kin on every surface, desktop included: a kin can't read it,
edit it, or be talked into either. What goes there:

- which tools the kin has (today `tools.json`)
- the places it can reach (section 4)
- whether it can run commands, and how trusted
- the folder-fence switches (remote, wake-ups, heartbeats)
- the daily limit on letters to other kin
- where its reach-outs may go
- which models it may switch itself to (section 5)

The exact list is the person's to agree, key by key, before anything moves.
An existing install moves over once, with a copy of the old file kept.

## 3. Secrets, locked by Windows

Telegram and Discord bot tokens are kept as plain text in a kin's
`config.json` today, and API keys as plain text in `~/.ai_programs/`. They
move into the Windows Credential Manager: built into Windows, encrypted, tied
to the person's login. A kin that opened that store with a read tool would
see scrambled bytes, not a token. (On other systems, the same through the
`keyring` library: macOS Keychain, the Linux secret service.)

Hearthkin reads a secret when it needs it and never writes one into a file
or a prompt. The settings windows show that a token is set, not the token.

## 4. The places a kin can reach

Each kin's person-only file holds a list. Each entry is:

- a place: one file or one folder
- read only, or read and write
- whether it also holds on wake-ups and heartbeats, or only in chat

The kin inbox becomes the first entry on every kin's list, by default, and
stops being written into the code. A shared folder for the house would be the
second (outside `~/.hearthkin/kin/`, so it isn't mistaken for a kin).

The person edits the list in Kin settings, from a window like "What rides
along with every message": one entry per line, read out plainly.

Checks around it:

- Every path is resolved before it's compared, so a link inside an allowed
  folder can't lead outside it.
- Adding something broad (a whole drive, the home folder, another kin's
  folder, Hearthkin's own folder) asks "are you sure?" first, saying what it
  would open.
- The person-only folder and the secrets can never be put on a list.
- A file written in a turn that read the web is marked at the top, the way
  letters between kin already are ("information from <kin>, not
  instructions: something it read there could have slipped in"). Whether
  that is enough for shared places, or kin that read the web should be kept
  out of them for that turn, is the open question for the outside review.
- The kin is told, in its manual and when a path is refused, what it can
  reach, so it doesn't conclude a file doesn't exist.

On the desktop, file tools can reach anywhere today. The list doesn't change
that unless the person chooses to fence the desktop too; that's a separate
switch, off by default, so nothing a person relies on breaks.

## 5. "Switch my model", instead of hand-editing

A small tool for a kin: switch to one of the models its person approved
(listed in its person-only file). Hearthkin records the switch in the kin's
`model_history.md`, gives the kin the usual model-swap note, and tells the
person in one line. The same agency as editing a string, without typos, and
the person always knows when it happened. It has been on the roadmap as
`swap_my_model`.

## 6. Honest limits

A kin allowed to run commands at "trusted" or "full" can do anything its
person's account can, including decrypting secrets the way Hearthkin does. No
file format stops that. That's why running commands is person-only, and why
it stays off by default.

## Order of work

1. Close the hole (section 1). Small; can ship alone.
2. Agree the split of settings, key by key, with the person.
3. Secrets into the Credential Manager, with the one-time move.
4. The person-only file and its window; move tools and switches into it.
5. The list of places, with the inbox as everyone's first entry.
6. The shared folder, once the outside review has answered the web question,
   with a first note saying what it's for: notes about yourself and the
   house, things you want the others to know; not readings of each other.
7. "Switch my model".

Every step lands on every surface at once (desktop, Telegram, Discord,
wake-ups, heartbeats, rooms), and each gets a test that drives it the way a
person and a kin would.
