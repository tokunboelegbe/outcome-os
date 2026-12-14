# Agent use

## Claude Code

After the owner approves a workspace installation, copy this whole directory to `.claude/skills/historical-data-preparation/` in that private project. Preserve the scripts, tests, schemas, license and examples. In a fresh session check that the host lists the skill and compare its loaded instructions with the pinned source. Then try the prompt below with tool permissions limited to the package and a temporary directory.

## Codex

For a project that supports repository skills, use `.agents/skills/historical-data-preparation/` with the same checks. If skill discovery is unavailable, explicitly read the pinned SKILL.md and README.md for this session. Run commands from this package directory. Obtain access to protected exports through the owner's existing controls.

## Other compatible clients

Read the complete pinned skill into the authorized session, then follow the local steps if a Linux shell is available. A chat-only client can guide an authorized operator through the commands. Never paste private contents into a chat to substitute for filesystem access. A successful CLI run does not verify a client's skill discovery or persistence.

## First-run prompt

> Use historical-data-preparation 0.1.0 on its bundled synthetic sample only. Check package version and run the offline tests and example. Return counts, a trace from one conflicting field back to all contributing rows, the result of a second identical run, and any limitations. Leave provider accounts, other files and any private data untouched.
