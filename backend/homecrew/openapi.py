"""Print the OpenAPI schema as JSON, without a database or any secrets.

python -m homecrew.openapi > ../frontend/openapi.json
"""

from __future__ import annotations

import json
import sys

from pydantic import SecretStr

from homecrew.config import Settings
from homecrew.main import create_app


def main() -> int:
    settings = Settings(
        environment="development",
        jwt_secret=SecretStr("schema-export-only"),  # pragma: allowlist secret
        log_level="WARNING",
    )
    schema = create_app(settings).openapi()
    json.dump(schema, sys.stdout, indent=2, sort_keys=True)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
