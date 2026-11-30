# Contributing

Bug reports, documentation fixes and code changes are welcome. For a bug, [open an issue](https://github.com/lukevaladie/MonheganAI/issues) with steps to reproduce it and what you expected to happen. Report security issues privately using the [security policy](SECURITY.md).

## Send a pull request

1. [Fork MonheganAI](https://github.com/lukevaladie/MonheganAI/fork), clone your fork and create a branch from `main` for your change.
2. Make your change and run the checks that exercise it. The [self-hosting guide](docs/self-hosting.md) explains how to set up a local workshop.
3. Push the branch to your fork and [open a pull request](https://github.com/lukevaladie/MonheganAI/compare) against `lukevaladie/MonheganAI`’s `main` branch. Describe what changed and how you checked it. Link a related issue if there is one.

A maintainer reviews the pull request and merges accepted changes. If the review calls for edits, push them to the same branch to update the pull request.

## Local checks

- To test the backend, activate your Python environment and run `python manage.py test --no-input` from `backend/`.
- To test the multiplayer rules, run `node --test runtime/rules.test.mjs` from the repository root.
- To check the frontend, run `npm run lint` and `npm run build` from `frontend/`.

The [release rehearsal](docs/self-hosting.md#rehearse-the-installation) exercises users, agents, Git, publishing and independent play.

Preserve existing SDK and rules imports, release manifests, save identifiers and checkpoint behavior. For a breaking runtime change, retain the previous registered runtime and its lockfile and add a compatibility fixture. Document how a creator opts in.

The platform uses AGPL-3.0-only and the portable components use MIT. Follow the license of the code you change. Keep creator-owned games, player data and deployment credentials out of contributions. [License notices](NOTICE.md)
