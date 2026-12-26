"""Optional macOS status item. Tk owns the event loop and all session changes."""

from collections import deque
from functools import cache


@cache
def _target_class():
    # Register one Objective-C class per process. AppKit doesn't retain targets.
    import objc
    from Foundation import NSObject

    class LocalAICompanionStatusTarget(NSObject):
        @objc.IBAction
        def companionAction_(self, sender):
            # Do not destroy Tk from inside a native menu callback.
            self.actions.append(sender.tag())

    return LocalAICompanionStatusTarget


OPEN, PARK, QUIT = 1, 2, 3


class StatusItem:
    def __init__(self, kit):
        self._bar = kit.NSStatusBar.systemStatusBar()
        self._target = _target_class().alloc().init()
        self.actions = deque()
        self._target.actions = self.actions
        menu = kit.NSMenu.alloc().initWithTitle_("Local AI Companion")
        menu.setAutoenablesItems_(False)
        self._summary = menu.addItemWithTitle_action_keyEquivalent_("全停止", None, "")
        self._summary.setEnabled_(False)
        menu.addItem_(kit.NSMenuItem.separatorItem())
        for tag, label in ((OPEN, "テスト画面を開く"), (PARK, "全停止してDockへ"), (QUIT, "終了")):
            entry = menu.addItemWithTitle_action_keyEquivalent_(label, b"companionAction:", "")
            entry.setTag_(tag)
            entry.setTarget_(self._target)
        self._previous = None
        self._item = self._bar.statusItemWithLength_(kit.NSVariableStatusItemLength)
        try:
            self._item.setMenu_(menu)
            self._button = self._item.button()
            self.update(False, False, False, False)
        except Exception:
            self.close()
            raise

    def update(self, allowed, input_on, reply_on, busy):
        # Only flags cross this boundary. No transcript, reply, or model name.
        state = (allowed, input_on, reply_on, busy)
        if state == self._previous:
            return
        if allowed:
            title = "AI 処理中" if busy else "AI 同意中"
            summary = "同意あり • 入力" + ("オン" if input_on else "オフ")
            summary += " • 返信" + ("オン" if reply_on else "オフ")
        else:
            title, summary = "AI 停止", "同意なし • 全停止"
        self._button.setTitle_(title)
        self._summary.setTitle_(summary)
        self._previous = state

    def close(self):
        item, self._item = self._item, None
        if item is not None:
            try:
                self._bar.removeStatusItem_(item)
            except Exception:
                # A native teardown failure must not prevent quitting Tk.
                pass


def create_status_item():
    try:
        import AppKit

        return StatusItem(AppKit)
    except Exception:
        # Missing, incompatible or partially initialized PyObjC: keep the Dock.
        return None
