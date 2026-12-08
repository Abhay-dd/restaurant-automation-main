# Restaurant OS: design system and design decisions

This folder is the single source of truth for how the product looks, reads and behaves. Code implements it in `frontend/src/styles/` and `frontend/src/components/`.

| File | What it settles | Skill it comes from |
|---|---|---|
| [principles.md](principles.md) | How to decide when two good options conflict | design-principles |
| [mood.md](mood.md) | Personality and visual direction | critique-brand-consistency, aesthetic-usability |
| [voice.md](voice.md) | How every label, error and empty state is written | ux-writing, content-strategy, interfaces-that-feel |
| [tokens.md](tokens.md) | Every colour, type, space, radius, shadow and motion value | design-token, color-system, typography-scale, spacing-system, motion-system, theming-system |
| [patterns.md](patterns.md) | Forms, feedback, loading, empty, error, dialog, navigation | form-design, feedback-patterns, loading-states, error-handling-ux, navigation-patterns |
| [information-architecture.md](information-architecture.md) | Navigation model per role | information-architecture, hicks-law, millers-law, serial-position-effect |
| [people-and-service.md](people-and-service.md) | Who uses it, their jobs, and the order-to-bill service blueprint | user-persona, jobs-to-be-done, service-blueprint, journey-map |
| [heuristic-evaluation.md](heuristic-evaluation.md) | What was wrong, how bad, and what was fixed | heuristic-evaluation, accessibility-audit, design-debt-audit, visual critiques |
| [qa-checklist.md](qa-checklist.md) | What to check before any UI change ships | design-qa-checklist, accessibility-test-plan |

## How the skill pack was used

The pack has 101 skills in 9 groups. They were applied like this:

- **Built into the product:** ui-design, interaction-design and design-systems. These cover tokens, type, spacing, colour, grids, gestalt laws, motion, forms, feedback, loading, navigation and dialogs.
- **Used to audit the result:** visual-critique, design-ops (QA, debt) and prototyping-testing (heuristic evaluation).
- **Used for the documents in this folder:** ux-strategy, designer-toolkit and design-research.
  - From ux-strategy and designer-toolkit: principles, IA, the service blueprint and voice.
  - From design-research: personas and jobs. These are **assumptions until validated with real staff** (see people-and-service.md).
- **Process skills, not screen changes:** sprint planning, A/B tests, surveys, interview scripts, diary studies, stakeholder alignment, case studies and decks. Use them when the team runs research or reviews.
