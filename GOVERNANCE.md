# Governance

Agent Spec is an open-source initiative started by Imbibe AI. This document says how decisions are made today and how that is meant to change as the community grows.

## Roles

- **Users** use the specification or the tools and are encouraged to open issues.
- **Contributors** have had a pull request merged.
- **Maintainers** review and merge pull requests, triage issues and cut releases. They are listed in [MAINTAINERS](#maintainers) below.
- **Specification editors** are maintainers who approve changes to SPECIFICATION.md and `schemas/`.

## Decisions

Most changes are decided in pull request review by lazy consensus: a maintainer approves, nobody objects within a reasonable time, it merges.

Changes to the specification (document shapes, references, expressions, validation rules, the build contract) use a lightweight proposal process:

1. **Issue.** Describe the problem and who has it.
2. **Proposal.** A short document (a comment or a file under `docs/proposals/`) with the change, alternatives considered, and its effect on existing projects and on each build target.
3. **Review.** At least 7 days open for comment, announced in the issue tracker.
4. **Decision.** Approved by two specification editors, or by one during the bootstrap phase below, with no unresolved objection from another maintainer.
5. **Change.** One pull request updates the schema, SPECIFICATION.md, models, tests and CHANGELOG.md.

If consensus cannot be reached, the maintainers vote; a simple majority decides and the reasoning is recorded in the issue.

## Bootstrap phase

Until there are at least three maintainers from at least two organizations, Imbibe AI maintainers hold the editor role and may approve specification changes alone. Proposals are still published and open for comment first.

## Toward neutral governance

The goal for `v1` is governance independent of any one company, either as a project under a neutral foundation or with a steering group in which no organization holds a majority. The milestones are in [ROADMAP.md](ROADMAP.md).

## Becoming a maintainer

Contributors with a record of helpful reviews and merged changes may be nominated by any maintainer. Nominations are approved by lazy consensus of the existing maintainers.

## Maintainers

- Imbibe AI maintainers (to be listed by name at the first release)

## Code of conduct and security

See [CONTRIBUTING.md](CONTRIBUTING.md#conduct) and [SECURITY.md](SECURITY.md).
