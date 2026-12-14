# Instructions for coding agents

These conventions apply to the Cura and Uranium repositories.

## Python code
- Use new-style typing: annotations (`list[int]`, `X | None`) rather than `# type:` comments.
- Private attributes, methods and constants (not used outside of their class or module) start with an underscore.
- Class-level (static) variables that are private use a double underscore and `snake_case` (e.g. `__ribbon_face_indices`). The public ones are in `CamelCase` (e.g. `FlagFirstPoint`), as in `LineTypes`.
- Do not leave debug log lines in production code.
- Give variables, attributes and constants a name that tells what they hold, not only their kind: avoid generic names like `vertices`, `indices`, `data`, `values`, `result` or `tmp` when something more specific can be said (e.g. `segment_vertices`, `ribbon_face_indices`). Keep the names short enough to stay readable.

## Comments and documentation
- Match the comment density of the surrounding code, and only comment what is not obvious from the code itself.
- Do not use Sphinx roles in docstrings (`:py:class:`, `:py:meth:`, `:py:attr:`, `:class:`, ...). Write the name between plain backticks instead, e.g. `` `LayerData` ``. Some old code still has them, do not add new ones.
- Do not use separator comments such as `# ---`.

## Tests
- Do not add new unit tests unless they are really needed.

## Git
- Do not commit unless explicitly asked to. Leave the changes in the working tree.
