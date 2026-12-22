# SPDX-License-Identifier: CC0-1.0
"""A stand-in for the conversation list, for tests that drive the reply code
without a window. It runs MessageList's own methods over a plain list, so a
test sees what the real one would hold."""

from message_list import MessageList


class ListDisplay:
    current, show = MessageList.current, MessageList.show
    _add, add, begin = MessageList._add, MessageList.add, MessageList.begin
    say = AppendText = MessageList.say
    next_part, tool = MessageList.next_part, MessageList.tool
    note, finish = MessageList.note, MessageList.finish
    _catch_up = MessageList._catch_up

    def __init__(self):
        self.items, self._live, self._stale = [], None, False
        self._labels, self._at = [], -1

    @property
    def text(self):
        return "\n".join(self._labels)

    def Clear(self):
        self.__init__()

    def HasFocus(self):
        return False

    def GetCount(self):
        return len(self._labels)

    def GetStrings(self):
        return list(self._labels)

    def GetString(self, i):
        return self._labels[i]

    def SetString(self, i, s):
        self._labels[i] = s

    def Set(self, labels):
        self._labels = list(labels)

    def Append(self, new):
        self._labels += [new] if isinstance(new, str) else list(new)

    def Delete(self, i):
        del self._labels[i]

    def GetSelection(self):
        return self._at

    def SetSelection(self, i):
        self._at = i
