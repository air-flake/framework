from airflake.plugins import Plugin, Manifest, Dependency
from airflake.plugins.manager import PluginManager

import os
Manifest("ab")
m = PluginManager(os.path.abspath("."))

m.run()

