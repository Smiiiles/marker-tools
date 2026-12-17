# Auto-convert in Claude (mdconv)

`mdconv` makes Claude read PDFs and office files as Markdown. PDFs and images go through `marker`, pptx/ppt/odp through LibreOffice and then `marker`, docx/xlsx/epub/msg/html/zip through [MarkItDown](https://github.com/microsoft/markitdown), and audio, video and video URLs through [transcribe](https://github.com/Smiiiles/transcribe). Results are cached in `~/.cache/mdconv`, keyed on file name, mtime and size, so a file is converted once and moving it with `mv` keeps the cache.

- **Claude Code** (also the Code tab in the desktop app): a `Read` hook swaps the file for its Markdown. No extra tokens. Images are left alone, so screenshots still reach Claude as pictures.
- **Claude desktop app, Chat tab**: a local MCP server with two tools: `to_markdown(path)` for documents and images, and `transcribe(path, language, track)` for audio, video and video URLs. Claude calls them by itself when you give it a file path or a video link, so there's no command to type. Files dragged into the chat are not converted: they're uploaded to Anthropic's servers, where the local server can't reach them, and Claude reads them with its own PDF reader. To get Marker output, paste the file's path instead of attaching the file.

## Install

```bash
cp ~/.local/src/marker-tools/mdconv.py ~/.local/bin/mdconv && chmod +x ~/.local/bin/mdconv
```

```bash
pipx install 'markitdown[docx,pptx,xlsx,xls,outlook]'
```

Test:

```bash
mdconv some.pdf
```

## Claude Code hook

Needs `jq`. Run the last command only once, a second run adds the hook twice.

```bash
[ -f ~/.claude/settings.json ] || echo '{}' > ~/.claude/settings.json
```

```bash
cp ~/.claude/settings.json ~/.claude/settings.json.bak
```

```bash
jq --arg c "$HOME/.local/bin/mdconv --hook" '.hooks.PreToolUse += [{"matcher":"Read","hooks":[{"type":"command","command":$c,"timeout":1800}]}]' ~/.claude/settings.json > ~/.claude/settings.json.new && mv ~/.claude/settings.json.new ~/.claude/settings.json
```

## Desktop app MCP

Linux:

```bash
cfg=~/.config/Claude/claude_desktop_config.json
```

macOS:

```bash
cfg=~/Library/"Application Support"/Claude/claude_desktop_config.json
```

Then:

```bash
cp "$cfg" "$cfg.bak" && jq --arg c "$HOME/.local/bin/mdconv" --arg p "$PATH" '.mcpServers.mdconv = {"command":$c,"args":["--mcp"],"env":{"PATH":$p}}' "$cfg" > "$cfg.new" && mv "$cfg.new" "$cfg"
```

Restart the desktop app.

## Windows

The installer sets up LibreOffice and MarkItDown, and `marker repair` installs `mdconv.py` with the other scripts. The cache is `%LOCALAPPDATA%\marker\mdconv`. Quit the Claude desktop app first (also from the tray), then:

```powershell
marker setup-claude
```

It adds the `Read` hook to `~\.claude\settings.json` and the `to_markdown` server to the desktop app's config (the Store version's under `%LOCALAPPDATA%\Packages\Claude_*`, the classic one in `%APPDATA%\Claude`). Both files are backed up to `.bak` first, and rerunning it changes nothing. Audio, video and URLs need `transcribe`, which is not ported to Windows, so they are skipped there.

## Notes

- Slides need LibreOffice (`soffice`). Audio, video and URLs need `transcribe`. Without them those file types are skipped.
- The first read of a PDF waits for `marker`: about a minute for a short one, longer for books. After that it comes from the cache.
- The hook lets Claude read PDFs and office files without a permission prompt.
- In the Chat tab, long conversions run in the background. After 45 seconds Claude gets "Still running" and asks again until the result is ready.
- Not yet tested on the 8 GB MacBook Air or on Windows.
