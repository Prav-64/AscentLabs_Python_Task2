"""Interactive numbered menu UI layered on top of pulse.tui.Terminal."""
import os
import queue
import sys
import threading


def menu_player(tui, start_in_menu):
    class MenuTerminal(tui.Terminal):
        def __init__(self, engine, screen):
            super().__init__(engine, screen)
            self.view = "menu" if start_in_menu else "queue"
            self.picked = ""

        def show(self, view):
            super().show("playlists" if view == "lists" else view)

        def _menu_items(self):
            return [
                ("Play / resume", self.play),
                ("Choose a playlist", lambda: self.show("playlists")),
                ("Import a playlist link", self.ask_link),
                ("Search and play a song", self.ask_search),
                ("Now playing / up next", lambda: self.show("queue")),
                ("Lyrics", self.load_lyrics),
                ("Related songs", self.load_related),
                ("Artist radio", lambda: self.ask("Artist radio (blank for current artist): ", self.start_radio)),
                ("Edit this playlist", lambda: self.show("edit")),
                ("Listening stats", lambda: self.show("stats")),
                ("Audio & settings", lambda: self.show("settings")),
                ("Keys", self.open_help),
                ("Save and quit", tui.QCoreApplication.quit),
            ]

        def _playlist_items(self):
            current = self.e.prefs.get("list_name") or ""
            out = [
                (f"{'♪ ' if n == current else ''}{n}  ({len(self.songs_of(n))} songs)", lambda n=n: self.pick(n))
                for n in sorted(self.saved_lists())
            ]
            return [
                *out,
                ("+ Import a playlist link", self.ask_link),
                ("+ New empty playlist", self.ask_new),
                ("Back", lambda: self.show("menu")),
            ]

        def _selected_playlist_items(self):
            return [
                ("Play from the start", self.play_picked),
                ("Choose a song", self.browse),
                ("Rename playlist", self.ask_rename),
                ("Duplicate playlist", self.duplicate_picked),
                ("Export playlist", self.ask_export),
                ("Delete this playlist", self.ask_delete),
                ("Back", lambda: self.show("playlists")),
            ]

        def _edit_items(self):
            e = self.e
            shuf_label = "Unshuffle (restore original order)" if e.shuffled else "Shuffle (playback order only)"
            return [
                ("Add a song", lambda: self.ask("Add song: ", self.add)),
                ("Remove a song", lambda: self.ask("Song to remove: ", lambda q: q and e.remove_song(q))),
                ("Favourite / unfavourite current", e.toggle_favourite),
                (shuf_label, lambda: e.reorder("shuffle")),
                ("Sort A-Z", lambda: e.reorder("sort", 0)),
                ("Sort Z-A", lambda: e.reorder("sort", 1)),
                ("Sort shortest / longest", lambda: e.reorder("sort", 2 if self.sort_order % 2 == 0 else 3)),
                ("Longest title", self.longest),
                ("Show playlist", lambda: self.show("queue")),
                ("Save as a named playlist", lambda: self.ask("Save as: ", lambda n: n and e.playlist_op("save", n))),
                ("Back", lambda: self.show("menu")),
            ]

        def items(self):
            if self.view == "menu":
                return self._menu_items()
            if self.view == "playlists":
                return self._playlist_items()
            if self.view == "playlist":
                return self._selected_playlist_items()
            if self.view == "settings":
                return [*self.setting_rows(), ("Back", lambda: self.show("menu"))]
            return self._edit_items()

        def screen_lines(self):
            height = 20 + (len(tui.help_lines()) if self.help else len(self.items() if self.in_menu() else self.rows()))
            lines = self.lines(80, height)
            hint = "Type a number and press Enter · b back · p play/pause · j next · k previous · q quit"
            lines.pop()
            if self.prompt:
                hint = "Type your answer and press Enter · leave it empty to cancel"
            tidy = [line for i, line in enumerate(lines) if line[0] or (i and lines[i - 1][0])]
            while tidy and not tidy[-1][0]:
                tidy.pop()
            return [*tidy, ("", False), (hint, False)]

        def command(self, line):
            if self.prompt:
                self.feed([*line, "enter"])
            elif self.help:
                self.help = False
            elif line.isdigit():
                number = int(line)
                if self.in_menu():
                    items = self.items()
                    if number == 0:
                        items[-1][1]()
                    elif 1 <= number <= len(items):
                        items[number - 1][1]()
                elif not number:
                    self.show("menu")
                elif number <= len(self.rows()):
                    self.row = self.cursor = number - 1
                    self.key("enter")
            elif line in ("p", "j", "k"):
                {"p": self.toggle, "j": self.e.play_next, "k": self.e.play_prev}[line]()
            elif line:
                self.key({"b": "esc"}.get(line, line[0]))

        def play(self):
            if not self.e.playlist:
                self.e.notify("This playlist is empty. Import or search first.")
                return
            if self.e.state in ("stopped", "paused"):
                self.toggle()
            self.show("queue")

        def pick(self, name):
            self.picked = name
            self.show("playlist")

        def play_picked(self):
            self.e.open_list(self.picked, 0)
            self.show("queue")

        def browse(self):
            self.opened = self.picked
            self.show("songs")

        def longest(self):
            from pulse.library import longest_title

            if self.e.playlist:
                title = self.e.playlist[longest_title(self.e.playlist)].title
                self.e.notify(f"Longest title: '{title}'")

        def ask_link(self):
            self.ask("Playlist link: ", lambda link: self.import_link(link, play=True))

        def ask_search(self):
            self.ask("Search: ", self.search)

        def ask_new(self):
            self.ask("New playlist name: ", lambda name: name and self.e.playlist_op("new", name))

        def ask_rename(self):
            def done(new_name):
                if new_name:
                    self.e.rename_list(self.picked, new_name)
                    self.picked = new_name

            self.ask(f"Rename '{self.picked}' to: ", done)

        def duplicate_picked(self):
            self.e.duplicate_list(self.picked)
            self.show("playlists")

        def ask_export(self):
            def done(path):
                if not path:
                    return
                ext = os.path.splitext(path)[1].lower()
                if ext in (".m3u", ".m3u8"):
                    self.e.export_as(self.picked, "m3u", path)
                elif ext == ".txt":
                    self.e.export_as(self.picked, "titles", path)
                else:
                    self.e.export_list(self.picked, path)

            self.ask("Export path (.json / .m3u / .txt): ", done)

        def ask_delete(self):
            def done(answer):
                if answer.lower() == "yes":
                    self.e.playlist_op("delete", self.picked)
                    self.show("playlists")

            self.ask(f"Delete '{self.picked}'? type yes: ", done)

        def in_menu(self):
            return self.view in ("menu", "playlists", "playlist", "edit", "settings")

        def list_key(self, k):
            if not self.in_menu():
                if self.view in ("queue", "stats", "lyrics", "related") and k in ("esc", "back", "q"):
                    self.show("menu")
                    return True
                return super().list_key(k)
            items = self.items()
            if k in ("up", "down"):
                self.row = (self.row + (1 if k == "down" else -1)) % len(items)
            elif k in ("home", "end"):
                self.row = 0 if k == "home" else len(items) - 1
            elif k == "enter":
                items[min(self.row, len(items) - 1)][1]()
            elif len(k) == 1 and k in "123456789":
                if int(k) < len(items):
                    items[int(k) - 1][1]()
            elif k == "0":
                items[-1][1]()
            elif k in ("esc", "back", "q"):
                if self.view == "menu":
                    if k == "q":
                        tui.QCoreApplication.quit()
                else:
                    self.show({"playlist": "playlists"}.get(self.view, "menu"))
            else:
                return False
            return True

        def footer(self, width, height):
            out = super().footer(width, height)
            if height >= 10:
                out[-1] = (
                    "↑↓ or number · Enter select · Esc back · " + tui.key_of("toggle") + " play/pause"
                    if self.in_menu()
                    else f"Esc menu · {tui.key_of('toggle')} play · l lyrics · e related · f fav · {tui.key_of('help')} help"
                )
            return out

        def _header_lines(self, width, height):
            e, song = self.e, self.e.current()
            title = {
                "menu": "Main menu",
                "playlists": "Choose a playlist",
                "playlist": f"Playlist: {self.picked}",
                "edit": "Edit playlist",
                "settings": "Audio & settings",
            }[self.view]
            top = []
            if height >= 16:
                shuf = " · shuffled" if e.shuffled else ""
                top += [f"PULSE PLAYER  ·  {self.current_name() or 'My queue'}  ·  {len(e.playlist)} songs{shuf}", ""]
            if height >= 12 and song:
                icon = {"playing": "▶", "paused": "‖", "loading": "…"}.get(e.state, "■")
                top += [f"{icon} {song.title}", self.progress(width), f"Next up: {self.next_up()}", ""]
            if height >= 5:
                top.append(title)
            return top

        def lines(self, width, height):
            if self.help or not self.in_menu():
                return super().lines(width, height)
            items = self.items()
            self.row = max(0, min(len(items) - 1, self.row))
            top = self._header_lines(width, height)
            bottom = self.footer(width, height)
            out = [(text, False) for text in top[:max(0, height - len(bottom) - 1)]]
            room = max(0, height - len(out) - len(bottom))
            first = max(0, min(self.row - room // 2, len(items) - room))
            for i, (label, _) in enumerate(items[first:first + room], first):
                number = "0" if i == len(items) - 1 else str(i + 1)
                out.append((f"{'>' if i == self.row else ' '} {number:>2}. {label}", i == self.row))
            out += [("", False)] * (height - len(out) - len(bottom))
            return out + [(text, False) for text in bottom]

    return MenuTerminal


def line_menu(tui, opts):
    """Line-buffered menu for consoles that cannot read single keys."""
    from PySide6.QtCore import QTimer
    from pulse.engine import Engine

    app = tui.QCoreApplication.instance() or tui.QCoreApplication(sys.argv[:1])
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    engine = Engine()
    ui = menu_player(tui, not (opts.links or opts.list or opts.play))(engine, sys.stdout)
    typed = queue.Queue()

    def read():
        while True:
            try:
                typed.put(input("> ").strip())
            except (EOFError, KeyboardInterrupt):
                typed.put(None)
                return

    def show():
        print("\n" + "\n".join(text for text, _ in ui.screen_lines()).rstrip(), flush=True)

    def check():
        while not typed.empty():
            line = typed.get()
            if line is None:
                app.quit()
                return
            ui.command(line)
            QTimer.singleShot(800, show)

    if opts.list:
        engine.open_list(opts.list, 0 if opts.play and not opts.links else -1)
    for number, link in enumerate(opts.links):
        ui.import_link(link, play=opts.play and number == 0)
    if opts.play and not opts.links and not opts.list:
        ui.toggle()
    timer = QTimer()
    timer.timeout.connect(check)
    timer.start(50)
    show()
    threading.Thread(target=read, daemon=True).start()
    try:
        app.exec()
    finally:
        engine.shutdown()
    print("Playlist saved. Bye!", flush=True)
    # Input thread stays blocked on stdin; os._exit avoids a teardown crash.
    os._exit(0)
