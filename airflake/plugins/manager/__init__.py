from ..base import Plugin

class PluginManager:
    def __init__(self):
        self.plugins: list[Plugin] = []