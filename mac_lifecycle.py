"""macOS window close choices and menu bar controls."""

import logging
import threading

import AppKit
import Foundation
import objc
from PyObjCTools import AppHelper

import server


LOG = logging.getLogger(__name__)
QUIT_BEHAVIORS = ("ask", "stop", "background")


class StatusActions(AppKit.NSObject, protocols=[
    objc.protocolNamed("NSWindowDelegate"), objc.protocolNamed("NSDraggingDestination"),
]):
    def showWindow_(self, sender):
        self.lifecycle.reveal()

    def stopService_(self, sender):
        self.lifecycle.finish()
    def draggingEntered_(self, drag):
        return AppKit.NSDragOperationCopy if dragged_paths(drag) else AppKit.NSDragOperationNone

    def performDragOperation_(self, drag):
        paths = dragged_paths(drag)
        if not paths:
            return False
        AppHelper.callAfter(self.lifecycle.receive_drop, paths)
        return True


def dragged_paths(drag):
    pasteboard = drag.draggingPasteboard()
    urls = pasteboard.readObjectsForClasses_options_(
        [Foundation.NSURL], {AppKit.NSPasteboardURLReadingFileURLsOnlyKey: True},
    )
    if urls:
        return [str(url.path()) for url in urls if url.path() is not None]
    return list(pasteboard.propertyListForType_(AppKit.NSFilenamesPboardType) or ())


class MacLifecycle:
    def __init__(self, window, preferences, *, show_window, begin_shutdown, stop_external_service, stage_files):
        self.window = window
        self.preferences = preferences
        self.show_window = show_window
        self.begin_shutdown = begin_shutdown
        self.stop_external_service = stop_external_service
        self.stage_files = stage_files
        self.confirming = False
        self.allow_close = False
        self.stopping = False
        self.hidden = False
        self.status_item = None
        self.actions = StatusActions.alloc().init()
        self.actions.lifecycle = self

    def get_quit_behavior(self):
        try:
            prefs = server.load_json(self.preferences, {})
        except (OSError, ValueError):
            return "ask"
        value = prefs.get("quit_behavior") if isinstance(prefs, dict) else None
        return value if value in QUIT_BEHAVIORS else "ask"

    def set_quit_behavior(self, value):
        if value not in QUIT_BEHAVIORS:
            raise ValueError("无效的退出选项")
        server.save_json(self.preferences, {"quit_behavior": value})

    def ask(self):
        alert = AppKit.NSAlert.alloc().init()
        alert.setMessageText_("退出 LAN Transfer？")
        alert.setInformativeText_("停止服务会结束正在进行的传输。保持后台运行时，可以从菜单栏重新打开窗口。")
        alert.addButtonWithTitle_("停止服务并退出")
        alert.addButtonWithTitle_("保持后台运行").setKeyEquivalent_("")
        alert.setShowsSuppressionButton_(True)
        alert.suppressionButton().setTitle_("记住我的选择")
        alert.addButtonWithTitle_("取消").setKeyEquivalent_("\x1b")
        response = alert.runModal()
        if response == AppKit.NSAlertFirstButtonReturn:
            choice = "stop"
        elif response == AppKit.NSAlertSecondButtonReturn:
            choice = "background"
        else:
            return None, False
        remember = alert.suppressionButton().state() == AppKit.NSControlStateValueOn
        return choice, remember

    def request_close(self):
        if self.allow_close:
            return True
        if self.confirming or self.stopping:
            return False
        self.confirming = True
        try:
            choice = self.get_quit_behavior()
            if choice == "ask":
                choice, remember = self.ask()
                if remember:
                    try:
                        self.set_quit_behavior(choice)
                    except OSError:
                        LOG.exception("Could not save the exit preference")
            if choice == "stop":
                AppHelper.callAfter(self.finish)
            elif choice == "background":
                AppHelper.callAfter(self.background)
            # Route Cmd+Q and window close through the same normal window cleanup.
            return False
        finally:
            self.confirming = False

    def install_reopen_handler(self):
        app_delegate = AppKit.NSApplication.sharedApplication().delegate()
        if app_delegate is None or hasattr(app_delegate, "applicationShouldHandleReopen_hasVisibleWindows_"):
            return

        def applicationShouldHandleReopen_hasVisibleWindows_(delegate, application, visible):
            if self.hidden:
                self.reveal()
                return False
            return True

        signature = objc._C_NSBOOL + b"@:@" + objc._C_NSBOOL
        objc.classAddMethods(type(app_delegate), [
            objc.selector(applicationShouldHandleReopen_hasVisibleWindows_, signature=signature),
        ])

    def install_status_item(self):
        if self.allow_close or self.status_item is not None:
            return
        self.install_reopen_handler()
        bar = AppKit.NSStatusBar.systemStatusBar()
        self.status_item = bar.statusItemWithLength_(AppKit.NSSquareStatusItemLength)
        button = self.status_item.button()
        image = AppKit.NSImage.imageWithSystemSymbolName_accessibilityDescription_(
            "arrow.left.arrow.right", "LAN Transfer",
        )
        if image is not None:
            image.setTemplate_(True)
            button.setImage_(image)
        else:
            button.setTitle_("LAN")
        button.setToolTip_("LAN Transfer")
        menu = AppKit.NSMenu.alloc().init()
        for title, selector in (
            ("打开 LAN Transfer", "showWindow:"), ("停止服务并退出", "stopService:"),
        ):
            item = menu.addItemWithTitle_action_keyEquivalent_(title, selector, "")
            item.setTarget_(self.actions)
        self.status_item.setMenu_(menu)
        status_window = button.window()
        status_window.setDelegate_(self.actions)
        status_window.registerForDraggedTypes_([AppKit.NSPasteboardTypeFileURL, AppKit.NSFilenamesPboardType])

    def background(self):
        if self.allow_close or self.stopping:
            return
        self.hidden = True
        self.window.hide()

    def receive_drop(self, paths):
        if not self.allow_close and not self.stopping:
            self.reveal()
            self.stage_files(paths)

    def remove_status_item(self):
        if self.status_item is not None:
            AppKit.NSStatusBar.systemStatusBar().removeStatusItem_(self.status_item)
            self.status_item = None

    def reveal(self):
        if not self.allow_close:
            self.hidden = False
            self.show_window()

    def finish(self):
        if self.allow_close or self.stopping:
            return
        if self.stop_external_service is None:
            self.close_window()
            return
        self.stopping = True

        def stop():
            try:
                self.stop_external_service()
            except (OSError, RuntimeError) as error:
                AppHelper.callAfter(self.show_stop_error, str(error))
            else:
                AppHelper.callAfter(self.close_window)

        threading.Thread(target=stop, daemon=True).start()

    def show_stop_error(self, reason):
        self.stopping = False
        self.reveal()
        alert = AppKit.NSAlert.alloc().init()
        alert.setMessageText_("无法停止后台服务")
        alert.setInformativeText_(reason)
        alert.addButtonWithTitle_("继续使用")
        alert.addButtonWithTitle_("仅关闭窗口")
        if alert.runModal() == AppKit.NSAlertSecondButtonReturn:
            self.close_window()

    def close_window(self):
        self.allow_close = True
        self.begin_shutdown()
        self.remove_status_item()
        self.window.destroy()
