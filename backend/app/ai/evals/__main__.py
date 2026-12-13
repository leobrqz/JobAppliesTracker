"""Allow ``python -m app.ai.evals`` from the backend directory."""
import sys

from app.ai.evals.cli import main

if __name__ == "__main__":
    sys.exit(main())
