# Tests

The tests replace the HTTP boundary and use synthetic responses. They need Python 3.12 and `dify_plugin` 0.11.1. Run them from the plugin directory:

```bash
python -m pip install -r requirements.txt
PYTHONPATH=. python -m unittest discover -s tests -v
```

Build the package with the [Dify plugin CLI](https://github.com/langgenius/dify-plugin-daemon/releases):

```bash
dify plugin package . -o osuite-0.1.1.difypkg
```

`.difyignore` keeps this directory out of the package.
