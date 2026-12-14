"""Load the pure engine without importing Home Assistant.

``custom_components/helm/__init__.py`` imports Home Assistant; the engine
package does not. Putting the integration folder on the path lets the tests
import ``engine`` alone.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "custom_components" / "helm"))
