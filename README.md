# benchmark

`benchmark` is a read-only command-line tool for producing auditable reports
from craft build logs.

The project is currently under development.

## Usage

```bash
benchmark analyze LOG [--json PATH] [--markdown PATH] [--plots DIR]
                      [--tool NAME] [--no-redact-paths]
```

Without `--json` or `--markdown`, the Markdown report is printed to stdout.
JSON output is validated by `schema/report-v1.schema.json`. The command exits
with 1 if the log cannot be opened and 2 for invalid arguments. `--plots`
writes SVG charts and requires the `plots` extra. `compare` is not implemented
yet.

Rewrite the golden reports after an intended output change with
`uv run pytest --update-golden`.
