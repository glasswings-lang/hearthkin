# SPDX-License-Identifier: CC0-1.0
"""The size and time limits a person can feel, in one place, each a setting.

These were numbers written into the code (22 Dec 2026): how big a picture may
be, how many files one Discord message may bring, how long a command may run.
Anyone who met one had no way to change it. They're app-wide, saved in the
app's settings, and shown in Preferences, Running tab, "Size and time limits".

Anything that needs one asks limit("...") at the moment it's needed, so a
change counts at once. 0 means no limit wherever a limit says so.
"""

GROUPS = (
    ("What people send", (
        ("limit_picture_mb", 8, 0, 500, "Biggest &picture (MB):",
         "Pictures added here, sent on Telegram or Discord, or shown to the "
         "looking model. Some model providers refuse pictures over 5 MB or so "
         "themselves. 0 means no limit."),
        ("limit_attach_words_kb", 256, 0, 65536,
         "Most &words shown from one file (KB):",
         "A kin sees a sent file's words straight away up to this size. A "
         "longer one sent on Telegram or Discord is saved for the kin, which "
         "sees the beginning and can read on with read_file. 256 KB is about "
         "45,000 words. 0 means show it all, however long."),
        ("limit_document_mb", 20, 0, 2000,
         "Biggest d&ocument, sound or other file (MB):",
         "The size of the file itself. Telegram won't let any bot fetch more "
         "than 20 MB, whatever you put here. 0 means no limit."),
        ("limit_files_each", 4, 0, 100,
         "Files rea&d from one message:",
         "For Discord, where one message can carry several, pictures and "
         "documents counted separately; and for files you name by their path "
         "here or on Telegram. If a Discord message brings more, you and the "
         "kin are both told which were left out. 0 means every one."),
        ("limit_voice_minutes", 15, 0, 600,
         "Longest &voice message (minutes):",
         "For voice messages turned into words. 0 means no limit."),
    )),
    ("People on Discord", (
        ("limit_discord_waiting", 3, 0, 1000,
         "Messages one person can have wai&ting:",
         "Past this, the person is told to send it again in a moment. 0 means "
         "no limit."),
        ("limit_discord_at_once", 3, 0, 100, "&Replies written at once:",
         "How many Discord replies one kin writes at the same time, in "
         "different places. The rest wait their turn. 0 means no limit."),
        ("limit_discord_gap_secs", 3, 0, 3600,
         "Seconds between replies to the same person (&gap):",
         "A message that comes sooner waits, and is still answered. 0 means "
         "no wait."),
    )),
    ("Listening and looking", (
        ("limit_listen_secs", 240, 10, 7200,
         "Longest &sound sent whole (seconds):",
         "A piece no longer than this is heard whole; so is a stretch the kin "
         "asks for. Longer ones are heard as clips. Longer listening costs "
         "more."),
        ("limit_listen_clips", 4, 1, 60, "Clips &from a longer piece:",
         "Spread from near its start to near its end."),
        ("limit_listen_clip_secs", 45, 5, 1800,
         "Length of &each clip (seconds):", ""),
        ("limit_senses_tokens", 1500, 100, 32768,
         "Longest &answer from the listening or looking model (tokens):",
         "What it may tell the kin. 1500 tokens is about 1,100 words."),
    )),
    ("The web, and commands", (
        ("limit_reply_room_tokens", 0, 0, 200000,
         "Room for think&ing and files, for a kin with tools (tokens):",
         "The most a kin with tools can use in one step for its thinking, its "
         "words and any file it writes, all together. How much it says is "
         "still its own reply length. When thinking uses all of this up, the "
         "reply is cut short. 0 means automatic: 8,000, or an eighth of the "
         "kin's context window when that's more, up to 32,000."),
        ("limit_web_mb", 1, 1, 100, "Most of a web page fetched (&MB):",
         "Pages are mostly under this. How much of the words the kin gets at "
         "once follows its own \"Tool result cap\", and it can read on from "
         "there."),
        ("limit_exec_secs", 600, 0, 86400,
         "Longest a comma&nd may run (seconds):",
         "A kin chooses how long to wait for each command; this is the most "
         "it can choose. 0 means no limit."),
    )),
    ("What's kept, and memory", (
        ("limit_own_wakeups", 8, 0, 1000,
         "Ma&ximum times a day a kin may wake itself:",
         "For the wake-ups a kin makes with set_wakeup, all its own together: "
         "one that comes at three times counts as three. The ones you set up "
         "don't count. Each one runs the kin's model. 0 means no limit."),
        ("limit_house_news_chars", 300, 0, 100000,
         "Longest line a kin can leave in the ho&use news (characters):",
         "On a heartbeat, a kin can leave one line for the others. 0 means "
         "any length."),
        ("limit_house_news_lines", 20, 0, 10000,
         "Biggest num&ber of house news lines given at once:",
         "The newest are given. The rest stay in house-news.md, in the house "
         "folder. 0 means all of them."),
        ("limit_file_backups", 5, 0, 1000,
         "Earlier copies &kept of each file:",
         "Before a kin changes a file, the old one is copied into its backups "
         "folder. 0 means keep every copy."),
        ("limit_anchor_chars", 8000, 0, 1000000,
         "Most of a voice anc&hor used (characters):",
         "A voice anchor goes with every message, so a long one costs more "
         "each time. The rest of a longer one isn't sent. 0 means all of it."),
        ("limit_compaction_wait_secs", 300, 0, 86400,
         "&Longest a message waits while a kin compacts (seconds):",
         "After this it's answered anyway, from the conversation as it was. "
         "0 means wait until the kin has finished."),
        ("limit_memory_files", 25, 0, 100000,
         "Memory files compared b&y meaning in one search:",
         "For memory search with an embedding model. The files whose words "
         "match best are compared first. 0 means all of them, which is slower "
         "for a kin with many."),
    )),
)

DEFAULTS = {row[0]: row[1] for _title, rows in GROUPS for row in rows}
_RANGE = {row[0]: (row[2], row[3]) for _title, rows in GROUPS for row in rows}


def clean(name, value):
    """`value` as a whole number inside the setting's range; its default when
    it isn't a number at all."""
    low, high = _RANGE[name]
    try:
        return max(low, min(high, int(value)))
    except (TypeError, ValueError, OverflowError):
        return DEFAULTS[name]


def limit(name):
    """The number in force now. 0 means no limit, where the setting allows
    it. Never raises."""
    try:
        from kin_persistence import CONFIG_FILE, DEFAULT_CONFIG, load_json
        value = load_json(CONFIG_FILE, DEFAULT_CONFIG).get(name)
    except Exception:
        value = None
    return clean(name, DEFAULTS[name] if value is None else value)


def limit_bytes(name):
    """A size setting in bytes, or None for no limit."""
    unit = 1024 if name.endswith("_kb") else 1024 * 1024
    n = limit(name)
    return n * unit if n else None


def over(size, name):
    """Is `size` bytes more than the size setting allows?"""
    most = limit_bytes(name)
    return most is not None and (size or 0) > most
