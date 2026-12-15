# Instructions for coding agents

These conventions apply to the Cura and Uranium repositories.

## Python code
- Use new-style typing: annotations (`list[int]`, `X | None`) rather than `# type:` comments.
- Use `CamelCase` for classes, `dromedaryCase` for methods, `snake_case` for variables (including member variables), and `ALL_CAPS` for constants.
- Use no underscore prefix for public names, a single leading underscore for protected names, and a double leading underscore for private names (not accessible by name in subclasses).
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
