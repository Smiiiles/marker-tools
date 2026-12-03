# Contributing

Thanks for wanting to help. Bug reports, ideas and pull requests are all welcome.

## Reporting a bug

Open an [issue](https://github.com/Smiiiles/marker-tools/issues). Describe what you did, what you expected and what happened instead. Also say which OS, GPU and RAM you have, what kind of file it was (PDF, scan, image folder), and include the full terminal output. Leave out paths, IPs, keys or anything else you don't want public.

## Making a change

1. Fork the repo and branch off `main`.
2. Make your change in the existing code style. Look at the surrounding code first so it fits in.
3. Convert a few test files with the commands your change touches, locally and in remote mode if it's affected. Check `bash -n` on shell scripts and `python3 -m py_compile` on Python files.
4. Open a pull request that says what changed and how you tested it.

For larger changes or new features, open an issue first, so the idea and approach can be discussed before you spend time on it.

## Review

Every pull request is reviewed before merging. Changes get extra attention when they touch:

- the installers, especially pinned versions and what they download
- remote mode: SSH, the shared folder and file permissions
- anything that deletes or moves files
- the mdconv cache and Claude hooks

If your change touches any of these, say so in the pull request and explain why it's needed.

## License

By contributing, you agree that your contributions are licensed under the GPL-3.0, the same as the rest of the project.

If you contribute code or text you didn't write, say where it's from and make sure its license allows it.
