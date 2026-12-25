# Add a pipeline component

- Give the component its own top-level module or package, README, and dependency file when needed. Document its command, inputs, output schema, and position in [the reproduction guide](reproduce.md).
- Resolve default paths from the checkout or the component's source location. Resolve explicit CLI file arguments from the calling directory and document any exceptions. Use the active Python interpreter for subprocesses.
- Keep datasets, caches, text, logs, and downloaded models in local paths. Add source, safe example settings, and aggregate artifacts to the root Git allowlist explicitly.
- Provide a small deterministic fixture when possible and check the component in a clean checkout with a different path. Pin tool and model versions used for reported results and record which artifacts are required for exact replay.
- For a sibling module with a CLI, follow the `__main__.py` convention and add its name to `vigomix.py` if readers should be able to launch it from another directory.
