# Contributing

Follow the [self-hosting guide](docs/self-hosting.md) to install the workshop. Run the test suite in `backend/` with `python manage.py test --no-input`, check the rules with `node --test runtime/rules.test.mjs`, then run the frontend lint and build. The [release rehearsal](docs/self-hosting.md#rehearse-the-installation) exercises users, agents, Git, publishing and independent play.

Preserve existing SDK and rules imports, release manifests, save identifiers and checkpoint behavior. For a breaking runtime change, retain the previous registered runtime and its lockfile and add a compatibility fixture. Document how a creator opts in. Include the commands you tested with your change.

The platform uses AGPL-3.0-only and the portable components use MIT. Follow the license of the code you change. Keep creator-owned games, player data and deployment credentials out of contributions. [License notices](NOTICE.md) · [Security reports](SECURITY.md)
