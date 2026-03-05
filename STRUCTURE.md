macpack/
│
├── macpack/
│   ├── __init__.py
│   ├── cli.py
│   ├── core/
│   │   ├── __init__.py
│   │   ├── analyzer.py
│   │   ├── collector.py
│   │   ├── optimizer.py
│   │   ├── bundler.py
│   │   └── packer.py
│   ├── builders/
│   │   ├── __init__.py
│   │   ├── plist.py
│   │   ├── launcher.py
│   │   └── stdlib_pruner.py
│   └── utils/
│       ├── __init__.py
│       ├── python_standalone.py
│       ├── rpath_fixer.py
│       ├── fs.py
│       ├── logger.py
│       └── errors.py
│
├── tests/
│   ├── unit/
│   │   ├── test_analyzer.py
│   │   ├── test_optimizer.py
│   │   └── test_plist.py
│   └── integration/
│       ├── test_pure_python_app.py
│       └── test_c_extension_app.py
│
├── docs/
│   ├── error-codes.md
│   └── faq.md
│
├── scripts/
│   └── download_python.sh
│
├── pyproject.toml
├── macpack.toml.example
└── README.md
