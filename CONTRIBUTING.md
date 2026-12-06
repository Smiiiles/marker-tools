# Contributing

Thanks for wanting to help. Bug reports, ideas and pull requests are all welcome.

## Reporting a bug

Open an [issue](https://github.com/Smiiiles/marker-tools/issues). Describe what you did, what you expected and what happened instead. Also say which OS, GPU and RAM you have, what kind of file it was (PDF, scan, image folder), and include the full terminal output. Leave out paths, IPs, keys or anything else you don't want public.

## Making a change

1. Fork the repo and branch off `main`.
2. Convert a few test files with the commands your change touches, locally and with `--server` if remote mode is affected.
3. Run the same checks as CI:

   ~~~
   shellcheck -S error -e SC2148 *.sh
   ruff check --select E9,F63,F7,F82 .
   ~~~

4. If users will notice the change, add a line under `[Unreleased]` in [CHANGELOG.md](CHANGELOG.md).
5. Open a pull request that says what changed and how you tested it.

Open an issue first for bigger changes or new features, so we can agree on the approach before you spend time on it.

## Be careful with

- the installers: what they download, from where, and the pinned versions. People pipe them straight into a shell, so a changed URL runs someone else's code on their machine, and a wrong Marker or PyTorch pin breaks every install
- anything that deletes or moves files, since it runs on folders of people's documents

Say in the pull request if your change touches any of these, and why.

## License

By contributing, you agree that your contributions are licensed under the GPL-3.0, the same as the rest of the project.

If you contribute code or text you didn't write, say where it's from and make sure its license allows it.
