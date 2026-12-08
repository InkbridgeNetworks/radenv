# radenv documentation

radenv tests FreeRADIUS servers that run in Docker containers. The pages below follow four kinds of documentation: a tutorial to learn radenv, how-to guides for tasks, an explanation of the concepts, and reference pages for the exact details.

## Tutorial

- [Write and run your first test](tutorial.md): install radenv, run a sample test, and read the results of a pass and a failure.

## How-to guides

- [Write an environment](howto/write-an-environment.md): connect FreeRADIUS containers to radenv with listeners, `linelog`, the test subnet script, and healthchecks.
- [Migrate from radenv 1](howto/migrate-from-radenv-1.md): install radenv 2, see what changes in environments and on the command line, and rewrite radenv 1 test files and Jinja templates with `radenv-migrate`.
- [Run radenv in CI](howto/run-in-ci.md): read exit codes, collect Test Anything Protocol (TAP) results, size the setup timeout, and keep the log files.

## Concepts

- [How radenv tests a server](concepts.md): events, states, checks, counts, when a state ends, the order of events, and event streams.

## Reference

- [Test file reference](reference/test-file.md): every key of a test file, the defaults, and the checks that radenv makes when radenv loads a test file.
- [Actions reference](reference/actions.md): every action, the parameters of each action, and what happens when an action fails.
- [Rules reference](reference/rules.md): paths, and every rule that a check can apply to a value.
- [Events reference](reference/events.md): the event format, the radenv 1 line format, `event_source`, and `access_request_reply`.
- [Command-line reference](reference/cli.md): every argument of `radenv`, `radenv-migrate`, `radenv-config`, and `radenv-setup`, and the exit codes.

## For developers

- [Development](development.md): add a rule or an action, and run the unit tests.
- [radenv 2.0 design](design/v2.md): the design of radenv 2, and the reasons for the design.
